# Running the MobiClues server

The server is Python 3.12, installed with uv. It runs locally for development and on DigitalOcean App Platform when hosted (see `docs/supabase.md`). Every model call goes to a cloud provider (`openai` or `gemini`) or to the offline `mock`. The local MLX models (Qwen-VL and FLUX) were removed in ADR 016.

```powershell
./scripts/server.ps1 setup
```

`setup` copies `server/.env.example` to `server/.env` if needed, installs dependencies, checks the Supabase schema revision, and seeds the corpus. First configure the development project's URL and service-role key and apply its pending [Supabase migrations](supabase.md#apply-the-migrations). The same database setup applies to local and hosted servers.

Use `MOBICLUES_PROVIDERS=mock` to run without model credentials. The running server still requires its Supabase credentials. The test suite supplies isolated credentials and databases. To use a real model, configure its provider and key in the server environment.

From the repository root:

| Command | What it does |
| --- | --- |
| `./scripts/server.ps1 dev` | Reload the API on `0.0.0.0:8000` |
| `./scripts/server.ps1 migrate` | Verify the schema revision after applying the SQL migrations to Supabase |
| `./scripts/server.ps1 check` | ruff, mypy, pytest on SQLite, and pytest again through the Data API driver |
| `./scripts/server.ps1 seed` | Load the 24 heritage (Hard) and 24 everyday (Easy) artifacts |
| `./scripts/server.ps1 openapi` | Rewrite `server/contracts/openapi.yaml` and regenerate `mobile/src/api/schema.d.ts` |
| `./scripts/server.ps1 verify-models` | Check model ids when a key is set; otherwise it skips |
| `./scripts/server.ps1 smoke` | One live call per configured provider; skips without a key |
| `./scripts/server.ps1 purge` | Clear the local blob directory if local image storage is configured |

Artifact pictures live only in the blob store, as `artifacts/{id}.jpg`; no pictures ship with the server. `cd server; uv run python -m scripts.render_corpus_images` draws one with the configured image provider (`gpt-image-2`) for every corpus artifact that has none, and saves it to that store (Supabase Storage when `SUPABASE_URL` is set, otherwise `data/blobs`). Each call is recorded in `ai_calls`, and the run stops at the daily budget cap. `--limit 1` draws a single picture to check first. It spends image credit.

`dev` listens on every interface so a phone can reach it. Set `bonjour = true` in `server/config/default.toml` when you want the machine to advertise `_mobiclues._tcp` with `api_version` in the TXT record.

While that server is running, the same process serves the API docs:

- Swagger UI at `http://127.0.0.1:8000/docs`
- ReDoc at `http://127.0.0.1:8000/redoc`
- The JSON spec at `http://127.0.0.1:8000/openapi.json`

`server/contracts/openapi.yaml` is the committed copy of that spec. The wire version in the file stays `1.0.0`. Changes are in `server/contracts/CHANGELOG.md`.

## Reaching the phone

The hosted App Platform URL is the normal choice. For a local server, use one of these, and rehearse on the network you will demo on.

1. Tailscale. `tailscale serve` publishes port 8000 with a `*.ts.net` certificate. The phone uses that HTTPS address.
2. Same Wi-Fi at home, with the machine's LAN address. This is often blocked on campus.
3. Personal Hotspot. Join the computer to the phone's hotspot and confirm the phone can open `172.20.10.x:8000/healthz`.
4. `cloudflared tunnel --url http://127.0.0.1:8000` if the others fail. The URL is public and changes every run, so do not turn authentication off.

Before a demo on a live provider, run `verify-models` and `smoke` within the hour. The mock provider is one config change away if the venue network fails.

`/healthz` and `/v1/meta` are the connection check. Everything else needs `Authorization: Bearer` with a Supabase access token.

Corpus claims are sourced from public heritage pages and still need a human to read them before they are treated as final. Face photos for a live detector run belong in `eval/private/` and are not committed.
