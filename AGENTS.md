# MobiClues

This repository holds the Expo phone app (`mobile/`), the FastAPI server (`server/`), and the shared HTTP contract (`contracts/`). The phone and the server meet only at `contracts/openapi.yaml`. The Expo app has its own rules in `mobile/AGENTS.md`.

```
contracts/   openapi.yaml, pii_patterns.json, fixtures/: the only thing both sides share
server/      FastAPI, Python 3.12 with uv. SQLite locally; Supabase Postgres when hosted on App Platform
supabase/    Supabase CLI project and SQL migrations for the hosted database (see docs/supabase.md)
mobile/      Expo SDK 58 app (React Native, Expo Router, TypeScript)
docs/        setup, privacy, demo script, ADRs
scripts/     server.ps1: Windows stand-in for the server Makefile
```

## Build rules for the server

1. Change an endpoint or field only by changing the FastAPI models, running `./scripts/server.ps1 openapi` (it rewrites `contracts/openapi.yaml` and regenerates `mobile/src/api/schema.d.ts`), and adding a line to `contracts/CHANGELOG.md`. Do not make a breaking change. Additive fields are fine.
2. Model ids, API keys, temperatures, tier cut-offs, weights, and timeouts live in `server/config/` and `server/.env`. Nothing model-specific is hardcoded.
3. Commit `.env.example` only. Never log keys, image bytes, or text extracted from a rejected image.
4. Every model call goes through `server/app/providers/` and is recorded in `ai_calls`.
5. Never hold a database transaction open across a network call. All model work happens first. The turn commits last, in one short transaction.
6. Tests travel with every change. `./scripts/server.ps1 check` (ruff, mypy in strict mode, pytest) and `npm run check` in `mobile/` must pass before each commit.
7. Use small Conventional Commits. Record decisions in `docs/adr/`.
8. Face photos used for evaluation stay in `eval/private/` and are never committed. Do not download photos of real people.
9. Stop when a key is missing, a model id fails verification, the contract would break, a corpus fact cannot be sourced, or spending would pass the budget cap.
10. A database schema change needs three parts: the SQLAlchemy model, an Alembic revision (for SQLite), and a new file in `supabase/migrations/` that also bumps `alembic_version`. Never edit a pushed migration. `tests/test_supabase_schema.py` fails when the models and the migrations disagree. Keep row level security on, with no grants to `anon` or `authenticated`, and grant new tables to `service_role`.
11. Hosted, the server reaches Supabase through the Data API (`DATABASE_URL=supabase`, `server/app/db/supabase_rpc.py`) with the service-role key and no database password. Keep database work in the existing shape: reads, then the writes, then one `commit()`. Writes are buffered until commit. `public.mobiclues_sql` stays executable by `service_role` only.
12. Players sign in with Supabase Auth (email + password) on the phone, using the anon key. The server only verifies tokens (`server/app/core/supabase_auth.py`) and accepts accounts whose `app_metadata.mobiclues` is `player` or `admin`. Create accounts only through the Auth Admin API, never by inserting into `public.users`. The service-role key never goes into `mobile/`.

The providers are `mock`, `gemini`, and `openai` (set in `server/config/default.toml`). The local MLX models (Qwen and FLUX) were removed (ADR 016); do not add them back. `./scripts/server.ps1 dev` listens on `0.0.0.0:8000`.
