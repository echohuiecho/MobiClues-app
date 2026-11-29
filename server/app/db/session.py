from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, event, text
from sqlalchemy.dialects import registry
from sqlalchemy.engine import Engine

from app.config import get_settings

# DATABASE_URL=supabase: SQLAlchemy over the Supabase Data API (service-role key, no password).
registry.register("supabase", "app.db.supabase_rpc", "SupabaseRpcDialect")

_engine: Engine | None = None


def uses_data_api(url: str) -> bool:
    return url.startswith("supabase")


@event.listens_for(Engine, "connect")
def _sqlite_pragmas(dbapi_connection: object, _connection_record: object) -> None:
    # The listener is global, so a Postgres connection must pass through untouched.
    if not isinstance(dbapi_connection, sqlite3.Connection):
        return
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.close()


def engine_options(url: str) -> dict[str, Any]:
    """Driver options for SQLite (local), the Supabase Data API, and direct Postgres."""
    if uses_data_api(url):
        settings = get_settings()
        return {
            "connect_args": {
                "url": settings.supabase_url,
                "key": settings.supabase_service_role_key,
            },
            # A "connection" is only a write buffer over a shared HTTP client.
            "pool_size": 10,
            "max_overflow": 10,
        }
    if url.startswith("sqlite"):
        return {"connect_args": {"check_same_thread": False, "timeout": 5}}
    if url.startswith("postgresql"):
        return {
            # Supabase's pooler in transaction mode (port 6543) cannot keep prepared statements.
            "connect_args": {"prepare_threshold": None, "connect_timeout": 10},
            # The pooler and App Platform both drop idle connections; check before reuse.
            "pool_pre_ping": True,
            "pool_size": 5,
            "max_overflow": 5,
            "pool_recycle": 300,
        }
    return {}


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        settings = get_settings()
        url = settings.database_url
        if url.startswith("sqlite:///") and not url.endswith(":memory:"):
            Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
        _engine = create_engine(url, **engine_options(url))
    return _engine


def reset_engine() -> None:
    global _engine
    if _engine is not None:
        _engine.dispose()
    _engine = None


def database_ok() -> bool:
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
