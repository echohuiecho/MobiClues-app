# Supabase: sign-in, database and images

Development and production use Supabase Auth for accounts and Supabase Postgres for game data. Each server connects to its configured project's Data API using `SUPABASE_URL` and the service-role key. Use a development project or a local Supabase stack for development. Photos use a private Storage bucket by default.

## Sign-in: Supabase Auth, email + password

```
phone ──signInWithPassword──▶ Supabase Auth      (supabase-js, public anon key)
phone ──Bearer access token──▶ MobiClues server  (verifies it with the project's public keys)
```

- **The phone** (`mobile/src/auth/supabaseSession.ts`) signs in with `supabase-js` and the project's **anon** key. The session is kept in the Keychain/Keystore (SecureStore, split into chunks) and refreshes itself while the app is in front. The anon key is public by design; the service-role key never ships in the app.
- **The server** (`server/app/core/supabase_auth.py`) verifies each access token locally against `<SUPABASE_URL>/auth/v1/.well-known/jwks.json`. Your project signs with ES256 keys, so no JWT secret is needed. It checks the issuer, audience `authenticated`, and expiry, with 60 s of clock leeway, and caches the keys for 10 minutes. On a learner's first request it creates their `public.users` row, keyed by the Supabase user id.
- **Only MobiClues accounts are accepted.** An account needs `app_metadata.mobiclues` = `player` or `admin`, which only the service-role key can set. Your project currently allows public sign-ups (`disable_signup: false`) and auto-confirms emails, so anyone with the anon key could create an account. They would get `401 This account is not a MobiClues learner`. Turning sign-ups off as well is still recommended: **Authentication → Sign In / Providers → Email → Allow new users to sign up: off**. Admin-created accounts keep working, because the Admin API ignores that switch.
- **Learner accounts are created by an admin** in the app (**Profile → New learner account**: name, email, password of at least 6 characters). The server calls the Auth Admin API, so the account is confirmed and tagged `player`.
- **The first admin** comes from the server's environment. On start-up, `MOBICLUES_ADMIN_EMAIL` + `MOBICLUES_ADMIN_PASSWORD` (+ optional `MOBICLUES_ADMIN_NAME`) are created in Supabase Auth as an admin if the email doesn't exist yet. An existing account keeps its password and is only promoted. More admins: `MOBICLUES_ADMIN_EMAILS` (emails) or `MOBICLUES_ADMIN_FRIEND_CODES`.
- **Retired:** device ("Explorer") accounts and the server's own name + password login. `POST /v1/auth/device` and `POST /v1/auth/login` answer `410 GONE`.

The app needs two public values in `mobile/.env` (from **Project Settings → API**):

```
EXPO_PUBLIC_SUPABASE_URL=https://<project-ref>.supabase.co
EXPO_PUBLIC_SUPABASE_ANON_KEY=<anon public key>
```

Mock practice mode needs neither: any email and password signs in to the fixture server.

```
supabase/
├── config.jsonc                               Supabase CLI project config (from `supabase init`)
└── migrations/
    ├── 20261129000000_initial_schema.sql      all 16 tables, indexes, RLS, alembic stamp 007
    ├── 20261129000100_blob_bucket.sql         private Storage bucket for images
    ├── 20261129000200_data_api_sql.sql        service-role Data API function
    ├── 20261130000100_learning_sessions.sql   workflow version, participants, and round snapshots
    ├── 20261130000200_session_discovery.sql   discovery evidence and final selection
    ├── 20261130000300_tutoring_memory.sql     tutoring actions, assessments, decisions and event order
    └── 20261130000400_curated_retrieval.sql  immutable publications and session corpus references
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

**Version guards.** Sessions and trades use SQLAlchemy's `version_id_col`, so every update says `... WHERE id = ... AND version = <old>`. The SQL function rejects such an update if it changes no row (SQLSTATE `MC409`), and the API answers 409 `VERSION_CONFLICT` or `TRADE_STALE`. Two phones racing on the same session, or accepting the same trade twice, can no longer both win. This applies on SQLite and direct Postgres as well.

**Database access.** Only `service_role` can execute `public.mobiclues_sql`. Keep the key in the server environment. All application tables use row level security, with access restricted to the service role. The database tests verify these grants.

## Publish the History corpus

Apply revision 011 to Supabase. Configure `QDRANT_URL` with the HTTPS cluster endpoint and `QDRANT_API_KEY` with collection read/write access on the server. The mobile app uses its existing FastAPI connection. On the server, run:

```sh
uv sync
uv run python -m scripts.publish_history
```

The importer reads the three supplied Markdown files and PNGs, generates JPEGs for the private Storage bucket, and publishes the passages and reveal images. Repeating the command reuses existing revisions. The first run downloads the configured FastEmbed ONNX weights. Give the application process access to the model cache across restarts. The server computes multilingual passage embeddings and CLIP visual embeddings on CPU. Only vectors and opaque track/revision identifiers go to Qdrant. Supabase stores the source text, book credit, scoring profile, and session pins. The book chapter accompanies each retrieved excerpt. The example scoring anchors supplied with the seed are qualitative.

In Profile → educator artifacts, create a draft, select History, enter the source citation, add the reading and reveal image, then publish. Edited readings become available to new sessions after a successful publication. The educator image search accepts a description and previews matching published images. In Chat, the track picker lists the published tracks. The tutor searches pinned passages only when its gate requests fresh evidence. The learner sees the target image after final submission.

## Apply the migrations

For projects managed through the dashboard SQL Editor, apply pending files from `supabase/migrations/` in filename order, each in one transaction. From revision 007 with the bucket and Data API migrations applied, run the learning sessions, session discovery and tutoring memory migrations in order. From revision 008, apply discovery and then tutoring memory. From revision 009, apply `20261130000300_tutoring_memory.sql` before updating the server and live phone client. From revision 010, apply `20261130000400_curated_retrieval.sql` before publishing the History corpus. From revision 011, apply the [session library migration](../supabase/migrations/20261201000100_session_library.sql). From revision 012, apply the [track assignment migration](../supabase/migrations/20261201000200_track_assignments.sql) before deploying the new server. The published corpus can be reused as indexed. Continue using the project's existing migration mechanism so its history stays consistent.

Revision 008 stops if an owner already has multiple active games. Inspect those records before choosing how to resolve them. Existing games receive the legacy workflow. Participant mappings are created on learning enrollment. The current learning snapshot is the session round matching `sessions.round_no`. It stores the committed turn sequence, assessment turn, latest clue, counters, and phase.

**With the CLI:** `npx supabase@latest link --project-ref <ref>` and `npx supabase@latest db push`. Note that both ask for the database password, because the CLI connects to Postgres directly.

## Configure the server

In `server/.env` (git-ignored) locally, or as encrypted variables on App Platform:

```
DATABASE_URL=supabase
SUPABASE_URL=https://<project-ref>.supabase.co
SUPABASE_SERVICE_ROLE_KEY=<service_role key from Project Settings → API>
```

Load the legacy game corpus with the seed command below. The [History publication workflow](#publish-the-history-corpus) indexes the three study targets separately.

```powershell
./scripts/server.ps1 seed
```

On start-up the server checks that `alembic_version` in the project matches the revision it expects, and stops with a clear message if the migrations weren't applied. `GET /healthz` reports `"database": "ok"` once the Data API answers.

For an existing development checkout, set `DATABASE_URL=supabase` before starting the updated server. Any previous local SQLite file stays on disk. Switching the connection selects the records in the configured Supabase project.

## Images: Supabase Storage

Photos, fusion pictures, and admin artifact pictures live in the private bucket `mobiclues-blobs` (JPEG only, 10 MB maximum, no policies).

- The server reads and writes the bucket with the service-role key (`server/app/storage/store.py`). The anon and authenticated keys can't list, read, or upload.
- Phones never talk to Storage. They load images from the server's `/v1/items/{id}/image` (owner only) and `/v1/artifacts/{id}/image`.
- Keys: `ab/cd/<sha256>.jpg` for photos and fusions (the same bytes are uploaded once), and `artifacts/<id>.jpg` for artifact pictures. This is the only copy of the 48 corpus pictures; none ship with the server. `scripts.render_corpus_images` redraws any that are missing (see `docs/setup.md`).
- Uploads run in a worker thread after the model calls and before the turn's commit.

| Variable | Meaning |
|---|---|
| `MOBICLUES_BLOB_STORE` | `supabase` or `local`. If unset, it's `supabase` when `SUPABASE_URL` and the key are both set. |
| `MOBICLUES_STORAGE_BUCKET` | Default `mobiclues-blobs` |

## App Platform environment

| Variable | Value |
|---|---|
| `MOBICLUES_ENV` | `prod` (the server then refuses to start without the Supabase settings) |
| `DATABASE_URL` | `supabase` |
| `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` | the dedicated MobiClues project |
| `OPENAI_API_KEY` | the OpenAI key |
| `MOBICLUES_PROVIDERS` | `openai` (sets every role; `MOBICLUES_PROVIDER_<ROLE>` changes one) |
| `MOBICLUES_ADMIN_EMAIL`, `MOBICLUES_ADMIN_PASSWORD`, `MOBICLUES_ADMIN_NAME` | the first admin, created in Supabase Auth on start-up |

Keep the daily spending cap in `server/config/default.toml` (`[budget] daily_usd_cap`) at a level you're happy to pay, and check the OpenAI model ids under `[models]` with `./scripts/server.ps1 verify-models`.

## Changing the schema

1. Change `server/app/db/models.py`, and add an Alembic revision for existing SQLite databases.
2. Add a new file under `supabase/migrations/` with the same change in SQL, and bump the `alembic_version` row to the new revision. Grant the new table to `service_role` and enable row level security on it. Never edit a migration that has already been applied.
3. Run `./scripts/server.ps1 check`. It runs the whole suite twice: on SQLite, and on a bundled Postgres through the Data API driver (`pytest --data-api`). `test_supabase_schema.py` fails if the models and the migrations disagree.
