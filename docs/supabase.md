# Supabase: database and images

The hosted server (DigitalOcean App Platform) keeps all game data in one Supabase project: rows in Postgres tables, images in a private Storage bucket. It needs only `SUPABASE_URL` and the service-role key. **No database password is used at run time.** Local development can keep using SQLite: the same SQLAlchemy models drive both.

```
supabase/
├── config.jsonc                               Supabase CLI project config (from `supabase init`)
└── migrations/
    ├── 20261129000000_initial_schema.sql      all 16 tables, indexes, RLS, alembic stamp 007
    ├── 20261129000100_blob_bucket.sql         private Storage bucket for images
    └── 20261129000200_data_api_sql.sql        public.mobiclues_sql: the server's door in, service_role only
```

Use a project of its own for MobiClues. The migration creates `public.users`, `public.sessions`, `public.items`, `public.messages`, `public.events` and 11 more tables, which would collide with another app's tables.

## How the server reaches the tables without a password

`DATABASE_URL=supabase` selects `server/app/db/supabase_rpc.py`, a SQLAlchemy dialect that talks to the Supabase **Data API** (PostgREST) with the service-role key. All 154 database calls in the server stay exactly as they are; only the driver underneath changed.

| SQLAlchemy does | The driver sends | HTTP calls |
|---|---|---|
| a SELECT | that statement to `rpc/mobiclues_sql` | 1 |
| INSERT / UPDATE / DELETE | nothing yet: the statement is buffered | 0 |
| `commit()` | every buffered write in one call, run by Postgres as one transaction | 1 |
| a SELECT while writes are buffered (autoflush) | the buffered writes + the SELECT, with `persist = false`: the read sees the writes, then they are rolled back | 1 |
| `rollback()` | nothing: the buffer is dropped | 0 |

A capture turn makes 15 calls in total: 14 reads and one write call that saves the item, score, clue, messages, snapshot, events, AI-call log and session together. If any of those rows fails, none is saved, the same all-or-nothing behaviour as before (ADR 003).

Values never enter the SQL text. SQLAlchemy renders `$3::INTEGER`. The driver turns that into `($1->>2)::INTEGER`, where `$1` is a JSON array of the values, and the SQL function runs it with `EXECUTE ... USING`.

**Version guards.** Sessions and trades use SQLAlchemy's `version_id_col`, so every update says `... WHERE id = ... AND version = <old>`. The SQL function rejects such an update if it changes no row (SQLSTATE `MC409`), and the API answers 409 `VERSION_CONFLICT` or `TRADE_STALE`. Two phones racing on the same expedition, or accepting the same trade twice, can no longer both win. This applies on SQLite and direct Postgres as well.

**Security.** `public.mobiclues_sql` runs any SQL, so only `service_role` may execute it. `anon` and `authenticated` cannot (`server/tests/test_data_api.py` checks this). The service-role key already has full power over the project through the dashboard APIs, so the function grants that key nothing new. The key must live only in the server's environment, never in `mobile/` or git. All 16 tables also keep row level security on, with no policies and no grants to `anon` or `authenticated`.

## Apply the migrations

**Without the database password:** open the project's **SQL Editor** in the dashboard and run the three files in `supabase/migrations/` in order (`…000000`, then `…000100`, then `…000200`). The CLI's migration history won't know about them. That's fine as long as later migrations are applied the same way.

**With the CLI:** `npx supabase@latest link --project-ref <ref>` and `npx supabase@latest db push`. Note that both ask for the database password, because the CLI connects to Postgres directly.

## Configure the server

In `server/.env` (git-ignored) locally, or as encrypted variables on App Platform:

```
DATABASE_URL=supabase
SUPABASE_URL=https://<project-ref>.supabase.co
SUPABASE_SERVICE_ROLE_KEY=<service_role key from Project Settings → API>
```

Then load the corpus once:

```powershell
./scripts/server.ps1 seed
```

On start-up the server checks that `alembic_version` in the project matches the revision it expects, and stops with a clear message if the migrations weren't applied. `GET /healthz` reports `"database": "ok"` once the Data API answers.

A direct Postgres connection still works if you ever want it (`DATABASE_URL=postgresql://…` with the Transaction pooler URI and password). The server needs only one of the two.

## Images: Supabase Storage

Photos, fusion pictures, and admin artifact pictures live in the private bucket `mobiclues-blobs` (JPEG only, 10 MB maximum, no policies).

- The server reads and writes the bucket with the service-role key (`server/app/storage/store.py`). The anon and authenticated keys can't list, read, or upload.
- Phones never talk to Storage. They load images from the server's `/v1/items/{id}/image` (owner only) and `/v1/artifacts/{id}/image`.
- Keys: `ab/cd/<sha256>.jpg` for photos and fusions (the same bytes are uploaded once), and `artifacts/<id>.jpg` for admin pictures. The 48 corpus pictures ship with the server in `server/corpus/images/`, and a saved admin picture takes priority over them.
- Uploads run in a worker thread after the model calls and before the turn's commit.

| Variable | Meaning |
|---|---|
| `MOBICLUES_BLOB_STORE` | `supabase` or `local`. If unset, it's `supabase` when `SUPABASE_URL` and the key are both set. |
| `MOBICLUES_STORAGE_BUCKET` | Default `mobiclues-blobs` |

## App Platform environment

| Variable | Value |
|---|---|
| `MOBICLUES_ENV` | `prod` (a missing JWT secret then stops the server instead of using the dev one) |
| `MOBICLUES_JWT_SECRET` | a long random string, at least 32 characters |
| `DATABASE_URL` | `supabase` |
| `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` | the dedicated MobiClues project |
| `OPENAI_API_KEY` | the OpenAI key |
| `MOBICLUES_PROVIDERS` | `openai` (sets every role; `MOBICLUES_PROVIDER_<ROLE>` changes one) |
| `MOBICLUES_ADMIN_NAME`, `MOBICLUES_ADMIN_PASSWORD` | the first admin, created on start-up |

Keep the daily spending cap in `server/config/default.toml` (`[budget] daily_usd_cap`) at a level you're happy to pay, and check the OpenAI model ids under `[models]` with `./scripts/server.ps1 verify-models`.

## Changing the schema

1. Change `server/app/db/models.py`, and add an Alembic revision for existing SQLite databases.
2. Add a new file under `supabase/migrations/` with the same change in SQL, and bump the `alembic_version` row to the new revision. Grant the new table to `service_role` and enable row level security on it. Never edit a migration that has already been applied.
3. Run `./scripts/server.ps1 check`. It runs the whole suite twice: on SQLite, and on a bundled Postgres through the Data API driver (`pytest --data-api`). `test_supabase_schema.py` fails if the models and the migrations disagree.
