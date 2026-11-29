"""The server on Supabase through the Data API: service-role key only, no database password.

Requests go through the real driver (app/db/supabase_rpc.py) and the real SQL function
(public.mobiclues_sql) on a bundled Postgres. Only PostgREST's HTTP layer is imitated.
"""

from __future__ import annotations

import io
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import psycopg
import pytest
from app.config import reset_settings
from app.db import supabase_rpc
from app.db.models import Session as SessionRow
from app.db.models import User
from app.db.session import get_engine, reset_engine
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from tests.auth_support import sign_in
from tests.pg_support import ANON_KEY, SERVICE_KEY, FakePostgrest, create_database


@pytest.fixture
def hosted(
    postgres_root: str,
    fake_postgrest: FakePostgrest,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> Iterator[str]:
    """The server configured exactly like App Platform: DATABASE_URL=supabase + the key."""
    database = create_database(postgres_root)
    monkeypatch.setenv("DATABASE_URL", "supabase")
    monkeypatch.setenv("SUPABASE_URL", fake_postgrest.url_for(database))
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", SERVICE_KEY)
    monkeypatch.setenv("MOBICLUES_BLOB_DIR", str(tmp_path / "blobs"))
    monkeypatch.setattr(supabase_rpc, "transport_factory", lambda url: fake_postgrest.transport())
    reset_settings()
    reset_engine()
    supabase_rpc.reset_transports()
    yield database
    reset_engine()
    supabase_rpc.reset_transports()


def _rpc(
    fake: FakePostgrest, database: str, key: str, statements: list[dict[str, Any]]
) -> httpx.Response:
    client = httpx.Client(transport=fake.transport())
    return client.post(
        f"{fake.url_for(database)}/rest/v1/rpc/mobiclues_sql",
        headers={"apikey": key, "Authorization": f"Bearer {key}"},
        json={"statements": statements, "persist": True},
    )


def test_only_the_service_role_can_run_sql(hosted: str, fake_postgrest: FakePostgrest) -> None:
    query = [{"sql": "SELECT count(*) AS n FROM users", "params": [], "kind": "query"}]
    allowed = _rpc(fake_postgrest, hosted, SERVICE_KEY, query)
    assert allowed.status_code == 200
    assert allowed.json()[0]["rows"] == [[0]]
    refused = _rpc(fake_postgrest, hosted, ANON_KEY, query)
    assert refused.status_code == 403
    assert refused.json()["code"] == "42501"
    with psycopg.connect(hosted) as connection:
        for role in ("anon", "authenticated"):
            can = connection.execute(
                b"SELECT has_function_privilege("
                b"%s, 'public.mobiclues_sql(json, boolean)', 'EXECUTE')",
                (role,),
            ).fetchone()
            assert can == (False,), role


def _user(user_id: str, code: str) -> User:
    from datetime import UTC, datetime

    return User(
        id=user_id,
        device_id=f"device-{user_id}",
        display_name="Explorer",
        friend_code=code,
        role="user",
        created_at=datetime.now(UTC),
    )


def test_a_transaction_commits_all_or_nothing(hosted: str) -> None:
    with Session(get_engine()) as db:
        db.add(_user("u1", "AAAAAA"))
        db.add(_user("u2", "AAAAAA"))  # same friend code: unique violation
        with pytest.raises(IntegrityError):
            db.commit()
    with Session(get_engine()) as db:
        assert db.scalar(select(text("count(*)")).select_from(User)) == 0
        db.add(_user("u1", "AAAAAA"))
        db.add(_user("u2", "BBBBBB"))
        db.commit()
        assert db.scalar(select(text("count(*)")).select_from(User)) == 2


def test_reads_see_pending_writes_without_committing(hosted: str) -> None:
    with Session(get_engine()) as db:
        db.add(_user("u1", "AAAAAA"))
        # Autoflush: the query must see the pending row, before anything is committed.
        assert db.scalar(select(User.friend_code).where(User.id == "u1")) == "AAAAAA"
        db.rollback()
    with Session(get_engine()) as db:
        assert db.get(User, "u1") is None


def test_values_round_trip_with_their_types(hosted: str) -> None:
    from datetime import UTC, datetime

    from app.db.models import Event

    stamp = datetime(2026, 11, 29, 3, 12, 9, 120000, tzinfo=UTC)
    payload = {"kind": "capture", "nested": [1, 2.5, None, "x"], "quote": 'it\'s "fine" $1'}
    with Session(get_engine()) as db:
        # The models declare no relationship(), so SQLAlchemy does not order parent before
        # child inside one flush; the app commits parents first, and so does this test.
        db.add(_user("u1", "AAAAAA"))
        db.commit()
        db.add(Event(id="e1", user_id="u1", type="t", payload=payload, created_at=stamp))
        db.commit()
    with Session(get_engine()) as db:
        event = db.get(Event, "e1")
        assert event is not None
        assert event.payload == payload
        assert event.created_at == stamp
        assert db.scalars(select(Event.id).where(Event.created_at > stamp)).all() == []


def test_a_stale_version_is_rejected(hosted: str) -> None:
    from datetime import UTC, datetime

    from app.db.models import Artifact

    now = datetime.now(UTC)
    with Session(get_engine()) as db:
        db.add(_user("u1", "AAAAAA"))
        db.commit()
        db.add(
            Artifact(
                id="a1",
                name_en="A",
                name_zh_hant="A",
                aliases=[],
                theme="t",
                profile={},
                clue_ladder=[],
                reveal={},
                sources=[],
                corpus_version="1",
                status="published",
            )
        )
        db.commit()
        db.add(
            SessionRow(
                id="s1",
                user_id="u1",
                artifact_id="a1",
                status="active",
                round_no=1,
                max_rounds=5,
                clue_level=1,
                version=1,
                started_at=now,
            )
        )
        db.commit()
    first, second = Session(get_engine()), Session(get_engine())
    a, b = first.get(SessionRow, "s1"), second.get(SessionRow, "s1")
    assert a is not None and b is not None
    a.version, b.version = 2, 2
    first.commit()
    with pytest.raises(DBAPIError) as raised:
        second.commit()
    assert getattr(raised.value.orig, "code", None) == "MC409"
    first.close()
    second.close()


def _jpeg() -> bytes:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (32, 32), (210, 180, 140)).save(buffer, format="JPEG")
    return buffer.getvalue()


def test_a_full_turn_runs_over_the_data_api(hosted: str, fake_postgrest: FakePostgrest) -> None:
    from app.main import app as api
    from fastapi.testclient import TestClient
    from scripts.seed import seed

    seed()  # checks alembic_version through the Data API, then loads the corpus
    client = TestClient(api)
    signed = sign_in(client, json={"device_id": "device-api", "display_name": "E"})
    assert signed.status_code == 200, signed.text
    client.headers["Authorization"] = f"Bearer {signed.json()['token']}"
    assert client.post("/v1/consent").status_code == 204
    started = client.post(
        "/v1/sessions",
        json={"theme": "food-culture", "difficulty": "easy"},
        headers={"Idempotency-Key": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"},
    )
    assert started.status_code == 201, started.text
    session_id = started.json()["id"]
    meta = {
        "exif_stripped": True,
        "faces_checked": False,
        "faces_found": 0,
        "pii_checked": False,
        "client_version": "1.0.0",
        "sanitize_ms": 1,
    }
    before = fake_postgrest.calls
    turn = client.post(
        f"/v1/sessions/{session_id}/turns/capture",
        files={"image": ("mug.jpg", _jpeg(), "image/jpeg")},
        data={"meta": json.dumps(meta)},
        headers={"Idempotency-Key": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", "If-Match": '"1"'},
    )
    capture_calls = fake_postgrest.calls - before
    assert turn.status_code == 200, turn.text
    assert turn.json()["session"]["version"] == 2

    stale = client.post(
        f"/v1/sessions/{session_id}/turns/capture",
        files={"image": ("mug.jpg", _jpeg(), "image/jpeg")},
        data={"meta": json.dumps(meta)},
        headers={"Idempotency-Key": "cccccccc-cccc-4ccc-8ccc-cccccccccccc", "If-Match": '"1"'},
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "VERSION_CONFLICT"

    assert client.get("/v1/inventory").status_code == 200
    assert client.get("/healthz").json()["database"] == "ok"
    with psycopg.connect(hosted) as connection:
        assert connection.execute(
            b"SELECT count(*) FROM items WHERE origin = 'capture'"
        ).fetchone() == (1,)
        assert connection.execute(b"SELECT version FROM sessions").fetchone() == (2,)
    # One capture: a handful of reads plus a single write call for the whole commit.
    print(f"Data API calls for one capture turn: {capture_calls}")
    assert capture_calls <= 30
