# ADR 013: Supabase Postgres for the hosted server

Date: 2026-11-29
Status: Accepted

## Context

The server moves from a laptop to DigitalOcean App Platform, so phones reach it at a fixed HTTPS address instead of over campus Wi-Fi. App Platform containers have no persistent disk, so the SQLite file can't stay.

## Decision

- Host the database on Supabase Postgres. `supabase/migrations/` holds the schema, translated from the SQLAlchemy models.
- Keep the SQLAlchemy models as the single description of the schema. SQLite stays the default for local development and tests. `test_supabase_schema.py` applies the Supabase migrations to a bundled Postgres (`pgserver`, a dev dependency) and compares them with the models, then plays a capture turn through the API on it.
- Use psycopg 3. Normalise `postgresql://` URLs to it, turn off prepared statements so Supabase's transaction pooler works, and pre-ping pooled connections.
- Turn on row level security on every table, with no policies, and revoke the `anon` and `authenticated` grants. The server is the only client of the database.
- Stamp `alembic_version` at 007 in the migration, so the server's startup `alembic upgrade head` is a no-op on Supabase.
- Keep images in a private Supabase Storage bucket (`mobiclues-blobs`), behind a small `BlobStore` interface with a local-folder backend for development. The server uses the service-role key over Storage's REST API (httpx, no new dependency). The bucket has no policies. Phones get images only through the server's ownership-checked routes.
- Let `MOBICLUES_PROVIDERS` and `MOBICLUES_PROVIDER_<ROLE>` override `[providers]`, so the hosted server runs on OpenAI without changing the committed config.

## Consequences

- A schema change now needs a model change, an Alembic revision (for SQLite), and a Supabase migration. The test catches a missing one.
- App Platform keeps nothing on its own disk: data goes to Supabase Postgres and images to Supabase Storage. Corpus pictures ship inside the server image.
- The service-role key is a server secret with full access to the project. It lives only in App Platform's encrypted environment variables. The anon key gives no access to game data or images.
- Orphaned images in the bucket are not cleaned up automatically. `purge_orphans` covers only the local folder.
