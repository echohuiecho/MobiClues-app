"""SQLAlchemy over the Supabase Data API: no database password, only the service-role key.

`DATABASE_URL=supabase` selects this dialect. Every model and query in the server stays as
it is. Underneath, a small DB-API driver posts SQL to the `public.mobiclues_sql` function
(supabase/migrations/20261129000200_data_api_sql.sql) through PostgREST:

* a SELECT is one HTTP call;
* INSERT/UPDATE/DELETE statements are buffered until `commit()` and sent together in one call,
  which Postgres runs as one transaction;
* a SELECT issued while writes are buffered (SQLAlchemy autoflush) sends the buffer and the
  SELECT with persist = false, so the read sees the pending writes and nothing is committed.

Values never enter the SQL text. SQLAlchemy renders `$n::TYPE` placeholders; the driver turns
them into `($1->>n-1)::TYPE`, where `$1` is a JSON array of the values.
"""

from __future__ import annotations

import datetime as dt
import decimal
import json
import re
import threading
import uuid
from collections.abc import Callable, Sequence
from typing import Any, Literal

import httpx
from sqlalchemy import types as sqltypes
from sqlalchemy.dialects.postgresql.base import PGDialect, PGExecutionContext
from sqlalchemy.dialects.postgresql.json import JSON as PGJSON
from sqlalchemy.engine.interfaces import BindTyping

FUNCTION = "mobiclues_sql"

# ---------------------------------------------------------------------------
# DB-API 2.0 surface
# ---------------------------------------------------------------------------

apilevel = "2.0"
threadsafety = 1
paramstyle = "numeric_dollar"


class Warning(Exception):  # noqa: A001 - DB-API name
    pass


class Error(Exception):
    pass


class InterfaceError(Error):
    pass


class DatabaseError(Error):
    def __init__(self, message: str, code: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.pgcode = code


class DataError(DatabaseError):
    pass


class OperationalError(DatabaseError):
    pass


class IntegrityError(DatabaseError):
    pass


class InternalError(DatabaseError):
    pass


class ProgrammingError(DatabaseError):
    pass


class NotSupportedError(DatabaseError):
    pass


class StaleWriteError(OperationalError):
    """A guarded UPDATE matched no row: someone else changed it first (SQLSTATE MC409)."""


_PLACEHOLDER = re.compile(r"\$(\d+)")
_QUERY_START = re.compile(r"^\s*(select|with|values|table|show)\b", re.IGNORECASE)
_DATA_CHANGE = re.compile(r"\b(insert|update|delete|merge)\b", re.IGNORECASE)
_WRITE_GUARD = re.compile(
    r"\b(?:version|turns\.status|corpus_publications\.revision_id)\s*=\s*\(\$1->>\d+\)",
    re.IGNORECASE,
)


def _to_json(value: Any) -> Any:
    if isinstance(value, dt.datetime | dt.date | dt.time):
        return value.isoformat()
    if isinstance(value, decimal.Decimal | uuid.UUID):
        return str(value)
    if isinstance(value, bytes | bytearray | memoryview):
        raise NotSupportedError("binary parameters are not supported over the Data API")
    return value


def _rewrite(sql: str) -> str:
    """$n becomes ($1->>n-1): the n-th entry of the JSON parameter array, as text."""
    return _PLACEHOLDER.sub(lambda m: f"($1->>{int(m.group(1)) - 1})", sql)


def _is_query(sql: str) -> bool:
    if not _QUERY_START.match(sql):
        return False
    # A WITH ... INSERT/UPDATE is a write; SQLAlchemy only emits these with RETURNING, which
    # this dialect turns off, so a leading WITH/SELECT is a read.
    return not (sql.lstrip()[:4].lower() == "with" and _DATA_CHANGE.search(sql))


class _Transport:
    """One pooled HTTP client per (url, key). Thread-safe."""

    def __init__(self, url: str, key: str, transport: httpx.BaseTransport | None, timeout_s: float):
        self.endpoint = url.rstrip("/") + f"/rest/v1/rpc/{FUNCTION}"
        self.client = httpx.Client(
            transport=transport,
            timeout=timeout_s,
            headers={
                "apikey": key,
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )

    def run(self, statements: list[dict[str, Any]], persist: bool) -> list[Any]:
        body = json.dumps({"statements": statements, "persist": persist}, default=_to_json)
        try:
            response = self.client.post(self.endpoint, content=body)
        except httpx.HTTPError as error:
            raise OperationalError(
                f"Supabase Data API unreachable: {type(error).__name__}"
            ) from None
        if response.status_code == 200:
            result = response.json()
            return list(result) if isinstance(result, list) else []
        raise _error_from(response)


def _error_from(response: httpx.Response) -> DatabaseError:
    try:
        body = response.json()
    except ValueError:
        body = {}
    code = str(body.get("code") or "")
    message = str(body.get("message") or f"Data API returned {response.status_code}")
    if code == "MC409":
        return StaleWriteError(message, code)
    if code.startswith("23"):
        return IntegrityError(message, code)
    if code in {"PGRST202", "42883"}:
        return ProgrammingError(
            f"{message}. Apply the Supabase migrations (public.{FUNCTION} is missing).", code
        )
    if code.startswith(("08", "53", "57", "40")) or response.status_code >= 500:
        return OperationalError(message, code)
    if response.status_code in (401, 403):
        return OperationalError(f"Data API refused the key ({response.status_code})", code)
    if code.startswith("22"):
        return DataError(message, code)
    return ProgrammingError(message, code)


_transports: dict[tuple[str, str], _Transport] = {}
_transports_lock = threading.Lock()

# Tests replace this to route calls to a local Postgres instead of a real PostgREST.
transport_factory: Callable[[str], httpx.BaseTransport | None] = lambda url: None  # noqa: E731


def _transport(url: str, key: str, timeout_s: float) -> _Transport:
    with _transports_lock:
        found = _transports.get((url, key))
        if found is None:
            found = _Transport(url, key, transport_factory(url), timeout_s)
            _transports[(url, key)] = found
        return found


def reset_transports() -> None:
    with _transports_lock:
        for transport in _transports.values():
            transport.client.close()
        _transports.clear()


class Cursor:
    arraysize = 1

    def __init__(self, connection: Connection) -> None:
        self.connection = connection
        self.description: list[tuple[Any, ...]] | None = None
        self.rowcount = -1
        self.lastrowid = None
        self._rows: list[tuple[Any, ...]] = []
        self._position = 0

    def _statement(self, sql: str, params: Sequence[Any] | None) -> dict[str, Any]:
        rewritten = _rewrite(sql)
        kind = "query" if _is_query(sql) else "exec"
        statement: dict[str, Any] = {
            "sql": rewritten,
            "params": list(params or ()),
            "kind": kind,
        }
        if kind == "exec" and sql.lstrip()[:6].lower() == "update":
            # SQLAlchemy's version_id_col adds "AND <table>.version = $n" to the WHERE clause.
            # Turn retries and corpus publications also compare the previous stored value.
            where = re.split(r"\bWHERE\b", rewritten, maxsplit=1, flags=re.IGNORECASE)
            if len(where) == 2 and _WRITE_GUARD.search(where[1]):
                statement["expect"] = 1
        return statement

    def execute(self, sql: str, params: Sequence[Any] | None = None) -> None:
        statement = self._statement(sql, params)
        self._rows, self._position, self.description = [], 0, None
        if statement["kind"] == "exec":
            self.connection._pending.append(statement)
            self.rowcount = 1
            return
        result = self.connection._query(statement)
        cols, rows = result.get("cols", []), result.get("rows", [])
        self.description = [(name, None, None, None, None, None, None) for name in cols]
        self._rows = [tuple(row) for row in rows]
        self.rowcount = len(self._rows)

    def executemany(self, sql: str, seq: Sequence[Sequence[Any]]) -> None:
        count = 0
        for params in seq:
            self.execute(sql, params)
            count += 1
        self.rowcount = count

    def fetchone(self) -> tuple[Any, ...] | None:
        if self._position >= len(self._rows):
            return None
        row = self._rows[self._position]
        self._position += 1
        return row

    def fetchmany(self, size: int | None = None) -> list[tuple[Any, ...]]:
        size = size or self.arraysize
        rows = self._rows[self._position : self._position + size]
        self._position += len(rows)
        return rows

    def fetchall(self) -> list[tuple[Any, ...]]:
        rows = self._rows[self._position :]
        self._position = len(self._rows)
        return rows

    def close(self) -> None:
        self._rows = []

    def setinputsizes(self, *args: Any) -> None:
        pass

    def setoutputsize(self, *args: Any) -> None:
        pass


class Connection:
    def __init__(self, url: str, key: str, timeout_s: float = 30.0) -> None:
        if not url or not key:
            raise InterfaceError(
                "DATABASE_URL=supabase needs SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY"
            )
        self._transport = _transport(url, key, timeout_s)
        self._pending: list[dict[str, Any]] = []
        self.closed = False

    def _query(self, statement: dict[str, Any]) -> dict[str, Any]:
        if self._pending:
            results = self._transport.run([*self._pending, statement], persist=False)
        else:
            results = self._transport.run([statement], persist=True)
        last = results[-1] if results else {}
        return last if isinstance(last, dict) else {}

    def cursor(self) -> Cursor:
        return Cursor(self)

    def commit(self) -> None:
        if self._pending:
            pending, self._pending = self._pending, []
            self._transport.run(pending, persist=True)

    def rollback(self) -> None:
        self._pending = []

    def close(self) -> None:
        self._pending = []
        self.closed = True


def connect(url: str = "", key: str = "", timeout_s: float = 30.0) -> Connection:
    return Connection(url, key, timeout_s)


# ---------------------------------------------------------------------------
# Types: render $n::TYPE, and turn JSON values from the wire back into Python
# ---------------------------------------------------------------------------


class _String(sqltypes.String):
    render_bind_cast = True


class _Integer(sqltypes.Integer):
    render_bind_cast = True


class _BigInteger(sqltypes.BigInteger):
    render_bind_cast = True


class _SmallInteger(sqltypes.SmallInteger):
    render_bind_cast = True


class _Boolean(sqltypes.Boolean):
    render_bind_cast = True


class _Float(sqltypes.Float[float]):
    render_bind_cast = True

    def result_processor(self, dialect: Any, coltype: Any) -> Callable[[Any], Any]:
        return lambda value: None if value is None else float(value)


class _Numeric(sqltypes.Numeric[decimal.Decimal]):
    render_bind_cast = True

    def result_processor(self, dialect: Any, coltype: Any) -> Callable[[Any], Any]:
        if self.asdecimal:
            return lambda value: None if value is None else decimal.Decimal(str(value))
        return lambda value: None if value is None else float(value)


class _DateTime(sqltypes.DateTime):
    render_bind_cast = True

    def result_processor(self, dialect: Any, coltype: Any) -> Callable[[Any], Any]:
        def process(value: Any) -> Any:
            return dt.datetime.fromisoformat(value) if isinstance(value, str) else value

        return process


class _Date(sqltypes.Date):
    render_bind_cast = True

    def result_processor(self, dialect: Any, coltype: Any) -> Callable[[Any], Any]:
        return lambda value: dt.date.fromisoformat(value) if isinstance(value, str) else value


class _Time(sqltypes.Time):
    render_bind_cast = True

    def result_processor(self, dialect: Any, coltype: Any) -> Callable[[Any], Any]:
        return lambda value: dt.time.fromisoformat(value) if isinstance(value, str) else value


class _JSON(PGJSON):
    render_bind_cast = True

    def result_processor(self, dialect: Any, coltype: Any) -> Callable[[Any], Any] | None:
        # row_to_json embeds JSON columns as JSON, so the value is already decoded.
        return None


class SupabaseRpcExecutionContext(PGExecutionContext):
    pass


class SupabaseRpcDialect(PGDialect):
    name = "postgresql"
    driver = "supabase_rpc"
    supports_statement_cache = True
    default_paramstyle = "numeric_dollar"
    bind_typing = BindTyping.RENDER_CASTS
    execution_ctx_cls = SupabaseRpcExecutionContext

    # Writes are buffered until commit, so nothing can come back from them.
    insert_returning = False
    update_returning = False
    delete_returning = False
    insert_executemany_returning = False
    use_insertmanyvalues = False
    postfetch_lastrowid = False
    supports_sane_rowcount = True
    supports_sane_multi_rowcount = False
    supports_server_side_cursors = False

    colspecs = {
        **PGDialect.colspecs,
        sqltypes.String: _String,
        sqltypes.Integer: _Integer,
        sqltypes.BigInteger: _BigInteger,
        sqltypes.SmallInteger: _SmallInteger,
        sqltypes.Boolean: _Boolean,
        sqltypes.Float: _Float,
        sqltypes.Numeric: _Numeric,
        sqltypes.DateTime: _DateTime,
        sqltypes.Date: _Date,
        sqltypes.Time: _Time,
        sqltypes.JSON: _JSON,
    }

    @classmethod
    def import_dbapi(cls) -> Any:
        import app.db.supabase_rpc as module

        return module

    def create_connect_args(self, url: Any) -> tuple[list[Any], dict[str, Any]]:
        # The URL is just "supabase://"; the project URL and key arrive in connect_args.
        return [], {}

    def _get_server_version_info(self, connection: Any) -> tuple[int, ...]:
        return (17, 0)

    def _get_default_schema_name(self, connection: Any) -> str:
        return "public"

    def _set_backslash_escapes(self, connection: Any) -> None:
        self._backslash_escapes = False

    def get_default_isolation_level(self, dbapi_conn: Any) -> Literal["READ COMMITTED"]:
        return "READ COMMITTED"

    def get_isolation_level(self, dbapi_connection: Any) -> Literal["READ COMMITTED"]:
        return "READ COMMITTED"

    def set_isolation_level(self, dbapi_connection: Any, level: str) -> None:
        if level != "READ COMMITTED":
            raise NotSupportedError("the Data API driver only runs READ COMMITTED")

    def get_isolation_level_values(self, dbapi_conn: Any) -> list[Literal["READ COMMITTED"]]:
        return ["READ COMMITTED"]

    def do_ping(self, dbapi_connection: Any) -> bool:
        cursor = dbapi_connection.cursor()
        cursor.execute("SELECT 1")
        return True

    def is_disconnect(self, e: Any, connection: Any, cursor: Any) -> bool:
        return (
            isinstance(e, OperationalError)
            and not isinstance(e, StaleWriteError)
            and ("unreachable" in str(e))
        )


dialect = SupabaseRpcDialect
