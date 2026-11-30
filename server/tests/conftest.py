from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from app import config as app_config
from app.config import reset_settings
from app.core import supabase_auth
from app.db import supabase_rpc
from app.db.session import reset_engine
from app.storage.store import reset_blob_stores

# Hosted settings that must never reach a test run, even when server/.env sets them.
# An empty value wins over .env, because the server loads .env without overriding the environment.
_HOSTED = (
    "QDRANT_URL",
    "QDRANT_API_KEY",
    "SUPABASE_URL",
    "SUPABASE_SERVICE_ROLE_KEY",
    "SUPABASE_JWT_SECRET",
    "MOBICLUES_STORAGE_BUCKET",
    "MOBICLUES_PROVIDERS",
    "MOBICLUES_ADMIN_EMAIL",
    "MOBICLUES_ADMIN_EMAILS",
    "MOBICLUES_ADMIN_NAME",
    "MOBICLUES_ADMIN_PASSWORD",
    *(
        f"MOBICLUES_PROVIDER_{role}"
        for role in (
            "CURATOR",
            "ALCHEMIST",
            "IMAGE",
            "ASSESSOR",
            "TUTOR",
            "REFEREE",
            "MERCHANT",
            "AUTHOR",
        )
    ),
)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--data-api",
        action="store_true",
        help="Run every test against Postgres through the Supabase Data API driver.",
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if not config.getoption("--data-api"):
        return
    skip = pytest.mark.skip(reason="SQLite-specific; not meaningful through the Data API")
    for item in items:
        if "sqlite_only" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(scope="session")
def postgres_root(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """A bundled Postgres for the whole run, shaped like a Supabase project."""
    pytest.importorskip("pgserver")
    from tests.pg_support import start_postgres

    try:
        server, uri = start_postgres(tmp_path_factory.mktemp("pgdata"))
    except Exception as error:  # pragma: no cover - depends on the machine
        pytest.skip(f"bundled Postgres did not start: {error}")
    yield uri
    server.cleanup()


@pytest.fixture(scope="session")
def fake_postgrest(postgres_root: str) -> Iterator[Any]:
    from tests.pg_support import FakePostgrest

    fake = FakePostgrest(postgres_root)
    yield fake
    fake.close()


@pytest.fixture(autouse=True)
def _reset_cached_state(
    request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path_factory: pytest.TempPathFactory,
) -> object:
    from tests.auth_support import FAKE_AUTH, reset_auth_state
    from tests.pg_support import SERVICE_KEY

    for name in _HOSTED:
        monkeypatch.setenv(name, "")
    # Sign-in goes to a fake Supabase Auth; images stay in a local folder.
    monkeypatch.setenv("SUPABASE_URL", "https://project.supabase.test")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", SERVICE_KEY)
    monkeypatch.setattr(supabase_auth, "transport_factory", lambda url: FAKE_AUTH.transport())
    monkeypatch.setenv("MOBICLUES_BLOB_STORE", "local")
    # No test writes images into server/data/blobs or rows into server/data/mobiclues.db;
    # a test may still point these elsewhere.
    scratch = tmp_path_factory.mktemp("state")
    monkeypatch.setenv("MOBICLUES_BLOB_DIR", str(scratch / "blobs"))
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{scratch / 'default.db'}")
    if request.config.getoption("--data-api"):
        _route_sqlite_to_data_api(request, monkeypatch)
    # Isolated backend injection for tests. The application accepts only the Supabase Data API.
    monkeypatch.setattr(app_config, "application_database_url", app_config.normalize_database_url)
    reset_settings()
    yield None
    reset_settings()
    reset_engine()
    reset_blob_stores()
    supabase_rpc.reset_transports()
    supabase_auth.reset_auth_clients()
    reset_auth_state()


def _route_sqlite_to_data_api(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each SQLite path a test asks for becomes its own Postgres database behind the Data API."""
    from tests.pg_support import SERVICE_KEY, create_database

    fake = request.getfixturevalue("fake_postgrest")
    original = app_config.normalize_database_url
    databases: dict[str, str] = {}

    def routed(url: str) -> str:
        if not url.strip().startswith("sqlite"):
            return original(url)
        if url not in databases:
            databases[url] = create_database(fake.root_uri)
        monkeypatch.setenv("SUPABASE_URL", fake.url_for(databases[url]))
        monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", SERVICE_KEY)
        return "supabase://"

    monkeypatch.setattr(app_config, "normalize_database_url", routed)
    monkeypatch.setattr(supabase_rpc, "transport_factory", lambda url: fake.transport())
