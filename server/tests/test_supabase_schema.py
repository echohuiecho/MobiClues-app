"""The Supabase migrations match the SQLAlchemy models, and the server runs on them.

The Postgres comes from tests/pg_support.py (bundled binaries, no Docker).
"""

from __future__ import annotations

import io
import json
from collections.abc import Iterator
from pathlib import Path

import app.db.models  # noqa: F401
import pytest
from app.config import normalize_database_url, reset_settings
from app.db.base import Base
from app.db.session import reset_engine
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.engine import Engine

from tests.auth_support import sign_in
from tests.pg_support import create_database

DIALECT = postgresql.dialect()


def _fresh_database(root_uri: str) -> str:
    return create_database(root_uri)


@pytest.fixture
def migrated(postgres_root: str) -> Iterator[Engine]:
    engine = create_engine(normalize_database_url(_fresh_database(postgres_root)))
    yield engine
    engine.dispose()


def _type_name(column_type: object) -> str:
    name = str(column_type.compile(dialect=DIALECT))  # type: ignore[attr-defined]
    return {"FLOAT": "DOUBLE PRECISION"}.get(name, name)


def test_every_model_table_and_column_matches(migrated: Engine) -> None:
    inspector = inspect(migrated)
    expected = set(Base.metadata.tables)
    assert set(inspector.get_table_names(schema="public")) == expected | {"alembic_version"}
    for table in Base.metadata.sorted_tables:
        reflected = {column["name"]: column for column in inspector.get_columns(table.name)}
        assert set(reflected) == {column.name for column in table.columns}, table.name
        for column in table.columns:
            got = reflected[column.name]
            assert got["nullable"] == column.nullable, f"{table.name}.{column.name} nullable"
            assert _type_name(got["type"]) == _type_name(column.type), f"{table.name}.{column.name}"


def test_keys_and_constraints_match(migrated: Engine) -> None:
    inspector = inspect(migrated)
    for table in Base.metadata.sorted_tables:
        primary = inspector.get_pk_constraint(table.name)["constrained_columns"]
        assert primary == [column.name for column in table.primary_key.columns], table.name

        foreign = {
            (tuple(fk["constrained_columns"]), fk["referred_table"], tuple(fk["referred_columns"]))
            for fk in inspector.get_foreign_keys(table.name)
        }
        wanted = {
            (
                tuple(element.parent.name for element in fk.elements),
                fk.referred_table.name,
                tuple(element.column.name for element in fk.elements),
            )
            for fk in table.foreign_key_constraints
        }
        assert foreign == wanted, table.name

        unique = {tuple(u["column_names"]) for u in inspector.get_unique_constraints(table.name)}
        model_unique = {(column.name,) for column in table.columns if column.unique}
        model_unique |= {
            tuple(column.name for column in constraint.columns)
            for constraint in table.constraints
            if constraint.__class__.__name__ == "UniqueConstraint"
        }
        assert unique == model_unique, table.name

        checks = {check["name"] for check in inspector.get_check_constraints(table.name)}
        model_checks = {
            str(constraint.name)
            for constraint in table.constraints
            if constraint.__class__.__name__ == "CheckConstraint"
        }
        assert model_checks <= checks, table.name


def test_tables_are_closed_to_the_data_api(migrated: Engine) -> None:
    with migrated.connect() as connection:
        open_tables = connection.scalars(
            text(
                "SELECT relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = 'public' AND c.relkind = 'r' AND NOT c.relrowsecurity"
            )
        ).all()
        assert open_tables == []
        for role in ("anon", "authenticated"):
            readable = connection.scalars(
                text(
                    "SELECT table_name FROM information_schema.table_privileges "
                    "WHERE table_schema = 'public' AND grantee = :role"
                ),
                {"role": role},
            ).all()
            assert readable == [], role


def test_the_blob_bucket_is_private(migrated: Engine) -> None:
    with migrated.connect() as connection:
        row = connection.execute(
            text(
                "SELECT public, allowed_mime_types FROM storage.buckets "
                "WHERE id = 'mobiclues-blobs'"
            )
        ).one()
    assert row.public is False
    assert row.allowed_mime_types == ["image/jpeg"]


def _jpeg() -> bytes:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (32, 32), (210, 180, 140)).save(buffer, format="JPEG")
    return buffer.getvalue()


def test_the_server_plays_a_turn_on_postgres(
    postgres_root: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.main import app as api
    from fastapi.testclient import TestClient
    from scripts.seed import seed

    url = _fresh_database(postgres_root)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("MOBICLUES_BLOB_DIR", str(tmp_path / "blobs"))
    reset_settings()
    reset_engine()
    seed()  # runs `alembic upgrade head`, which must be a no-op on the migrated database

    client = TestClient(api)
    signed = sign_in(client, json={"device_id": "device-pg", "display_name": "Explorer"})
    assert signed.status_code == 200
    client.headers["Authorization"] = f"Bearer {signed.json()['token']}"
    assert client.post("/v1/consent").status_code == 204
    started = client.post(
        "/v1/sessions",
        json={"theme": "food-culture", "difficulty": "easy"},
        headers={"Idempotency-Key": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"},
    )
    assert started.status_code == 201
    session_id = started.json()["id"]

    meta = {
        "exif_stripped": True,
        "faces_checked": False,
        "faces_found": 0,
        "pii_checked": False,
        "client_version": "1.0.0",
        "sanitize_ms": 1,
    }
    key = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
    turn = client.post(
        f"/v1/sessions/{session_id}/turns/capture",
        files={"image": ("mug.jpg", _jpeg(), "image/jpeg")},
        data={"meta": json.dumps(meta)},
        headers={"Idempotency-Key": key, "If-Match": '"1"'},
    )
    assert turn.status_code == 200, turn.text
    assert turn.json()["session"]["version"] == 2
    replay = client.post(
        f"/v1/sessions/{session_id}/turns/capture",
        files={"image": ("mug.jpg", _jpeg(), "image/jpeg")},
        data={"meta": json.dumps(meta)},
        headers={"Idempotency-Key": key, "If-Match": '"1"'},
    )
    assert replay.headers["Idempotent-Replay"] == "true"

    inventory = client.get("/v1/inventory")
    assert inventory.status_code == 200
    assert any(item["origin"] == "capture" for item in inventory.json()["items"])
    assert client.get("/v1/trades").status_code == 200
    assert client.get("/healthz").json()["database"] == "ok"

    engine = create_engine(normalize_database_url(url))
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "012"
        assert connection.scalar(text("SELECT count(*) FROM artifacts")) > 0
    engine.dispose()
    reset_engine()


def test_supabase_urls_use_psycopg() -> None:
    assert normalize_database_url("postgresql://u:p@h:6543/postgres").startswith(
        "postgresql+psycopg://"
    )
    assert normalize_database_url("postgres://u:p@h/db").startswith("postgresql+psycopg://")
    assert normalize_database_url("sqlite:///./data/x.db") == "sqlite:///./data/x.db"
