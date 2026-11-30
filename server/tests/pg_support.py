"""A throwaway Postgres shaped like a Supabase project, and a stand-in for its Data API.

`pgserver` (a dev dependency) runs real Postgres binaries without Docker. The roles anon,
authenticated, and service_role, and the storage.buckets table, are created by hand to match
what the Supabase migrations expect. `FakePostgrest` answers POST /rest/v1/rpc/mobiclues_sql
the way PostgREST does: it switches to service_role and calls the real SQL function.
"""

from __future__ import annotations

import json
import threading
import uuid
from pathlib import Path
from typing import Any

import httpx
import psycopg
from app.config import SERVER_ROOT

MIGRATIONS = SERVER_ROOT.parent / "supabase" / "migrations"
SERVICE_KEY = "test-service-role-key"
ANON_KEY = "test-anon-key"


def migration_sql(through: str | None = None) -> str:
    files = sorted(MIGRATIONS.glob("*.sql"))
    if through is not None:
        files = [path for path in files if path.name <= through]
    assert files, f"no migrations in {MIGRATIONS}"
    return "\n".join(path.read_text(encoding="utf-8") for path in files)


def start_postgres(data: Path) -> tuple[Any, str]:
    import pgserver

    server = pgserver.get_server(str(data), cleanup_mode="stop")
    uri = server.get_uri()
    with psycopg.connect(uri, autocommit=True) as connection:
        for role, extra in (("anon", ""), ("authenticated", ""), ("service_role", " BYPASSRLS")):
            found = connection.execute(
                b"SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)
            ).fetchone()
            if not found:
                connection.execute(f"CREATE ROLE {role} NOLOGIN{extra}".encode())
    return server, uri


def create_database(root_uri: str, *, through: str | None = None) -> str:
    """A new database with the storage stub and every Supabase migration applied."""
    name = f"mc_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(root_uri, autocommit=True) as connection:
        connection.execute(f'CREATE DATABASE "{name}"'.encode())
    url = root_uri.rsplit("/", 1)[0] + f"/{name}"
    with psycopg.connect(url) as connection:
        connection.execute(
            b"CREATE SCHEMA storage; CREATE TABLE storage.buckets ("
            b"id text PRIMARY KEY, name text NOT NULL, public boolean DEFAULT false, "
            b"file_size_limit bigint, allowed_mime_types text[])"
        )
        # Raw psycopg without parameters, so `%I` in the SQL is not read as a placeholder.
        connection.execute(migration_sql(through).encode())  # type: ignore[call-overload]
    return url


class FakePostgrest:
    """Routes https://<database>.data-api.test/rest/v1/rpc/mobiclues_sql to that database."""

    def __init__(self, root_uri: str) -> None:
        self.root_uri = root_uri
        self.calls = 0
        self._connections: dict[str, psycopg.Connection[Any]] = {}
        self._lock = threading.Lock()

    @staticmethod
    def url_for(database_url: str) -> str:
        return f"https://{database_url.rsplit('/', 1)[1]}.data-api.test"

    def _connection(self, database: str) -> psycopg.Connection[Any]:
        found = self._connections.get(database)
        if found is None or found.closed:
            found = psycopg.connect(self.root_uri.rsplit("/", 1)[0] + f"/{database}")
            self._connections[database] = found
        return found

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.path != "/rest/v1/rpc/mobiclues_sql" or request.method != "POST":
            return httpx.Response(404, json={"code": "PGRST202", "message": "not found"})
        key = request.headers.get("apikey")
        if request.headers.get("authorization") != f"Bearer {key}":
            return httpx.Response(401, json={"code": "PGRST301", "message": "bad JWT"})
        role = {SERVICE_KEY: "service_role", ANON_KEY: "anon"}.get(key or "")
        if role is None:
            return httpx.Response(401, json={"code": "PGRST301", "message": "bad JWT"})
        body = json.loads(request.content)
        database = request.url.host.split(".", 1)[0]
        with self._lock:
            self.calls += 1
            connection = self._connection(database)
            try:
                connection.execute(f"SET LOCAL ROLE {role}".encode())
                row = connection.execute(
                    b"SELECT public.mobiclues_sql(%s::json, %s)::text",
                    (json.dumps(body["statements"]), bool(body.get("persist", True))),
                ).fetchone()
                connection.commit()
            except psycopg.Error as error:
                connection.rollback()
                code = error.sqlstate or "XX000"
                status = 409 if code.startswith("23") else 403 if code == "42501" else 400
                message = error.diag.message_primary or str(error)
                return httpx.Response(
                    status, json={"code": code, "message": message, "details": None, "hint": None}
                )
        assert row is not None
        return httpx.Response(
            200, content=row[0].encode(), headers={"Content-Type": "application/json"}
        )

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)

    def close(self) -> None:
        for connection in self._connections.values():
            connection.close()
        self._connections.clear()
