# ADR 014: The server reaches Supabase through the Data API

Date: 2026-11-29
Status: Accepted. Supersedes the "direct Postgres connection" part of ADR 013.

## Context

ADR 013 connected the server to Supabase Postgres directly, which needs the database password. We want the hosted server to need only `SUPABASE_URL` and the service-role key, the same credentials it already uses for Storage.

The server makes 154 database calls through SQLAlchemy, in 16 files. Rewriting them as Data API requests would also break the one-transaction-per-turn rule (ADR 003), because each Data API request commits on its own.

## Decision

Keep every model and query. Add a SQLAlchemy dialect (`server/app/db/supabase_rpc.py`, selected by `DATABASE_URL=supabase`) whose DB-API driver posts SQL to one Postgres function, `public.mobiclues_sql`, through PostgREST:

- Each read is one call.
- Writes are buffered and sent together at commit, so Postgres runs them as one transaction.
- A read during pending writes sends both with `persist = false`. The read sees the writes, and the function rolls them back.
- Values travel as a JSON array, referenced as `($1->>n)::TYPE`. They are never spliced into SQL.
- Only `service_role` can execute the function.

Add `version_id_col` (with the application still choosing the version) to sessions and trades, so concurrent updates fail with a 409 instead of overwriting each other. Keep `BEGIN IMMEDIATE` for SQLite only.

## Consequences

- No database password at run time. Applying migrations without the password means running them in the dashboard SQL Editor; the CLI still needs it.
- Every database call site stays unchanged. The data path is about 450 lines of driver plus one SQL function.
- A capture turn takes 15 HTTP calls instead of a pooled TCP connection. The extra latency is small next to the model calls.
- `public.mobiclues_sql` executes arbitrary SQL for whoever holds the service-role key. That key already has full control of the project, so the key must stay server-side.
- `./scripts/server.ps1 check` runs the full suite through this driver against a bundled Postgres (`pytest --data-api`). Only PostgREST's HTTP layer is imitated; a run against a real Supabase project remains a manual step.
