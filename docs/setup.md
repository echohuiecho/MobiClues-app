# Running the MobiClues server

The server is Python 3.12, installed with uv, and it runs on the Mac itself. Docker is not used, because a container on macOS cannot reach the GPU that local models need.

```sh
cd server
uv sync
cp .env.example .env
```

The committed config points every role at `mlx`. `make check` points those roles at `mock` for the test run and restores `mlx` afterwards, so the suite does not load a model. A scripted session with no model load still needs the roles set to `mock` in `server/config/default.toml`. Put `GEMINI_API_KEY` or `OPENAI_API_KEY` in `.env` when you want a cloud provider.

## Local models on a 16 GB Mac

Qwen-VL reads photos. FLUX draws a fusion card. After the first use, both stay loaded. A single queue runs one of those jobs at a time, in the order the requests arrived. On a 16 GB Mac that can push the machine into swap; FLUX still uses its low-RAM settings.

```sh
cd server
uv sync --extra local
```

The weight ids are `mlx_text` and `mlx_image` in `server/config/default.toml`. From the repository root, `make pull-models` downloads those weights into the Hugging Face cache before `make dev`. A phone is not required. The files are not part of the git repository. A 7B vision model is a one-line change of `mlx_text` if you want it. Do not use a 2-bit FLUX build. Set `curator`, `assessor`, `tutor`, and `alchemist` to `mlx` for understanding, and set `image` to `mlx` only if you want local fusion pictures. Leave `image` as `mock` if you only want local descriptions. Restart `make dev` after that change. The `[prompts]` values stay `v1`; they are prompt versions, not the model switch.

When a provider is `mlx`, `make dev` loads Qwen and then FLUX before it accepts requests. Later turns reuse those processes. A local assessor scores the photo once. If the Mac is killed during an image, the mflux `--low-ram` path is already on; a second knob is the Klein small text encoder, documented by mflux for `flux2-klein-4b`.

From the repository root:

| Command | What it does |
| --- | --- |
| `make dev` | Reload the API on `0.0.0.0:8000` |
| `make pull-models` | Download the configured local weights; no phone needed |
| `make check` | ruff, mypy, and pytest |
| `make seed` | Load the 24 heritage (Hard) and 24 everyday (Easy) artifacts |
| `make corpus-images` | Draw FLUX pictures for artifacts that still show a colour-field placeholder |
| `make openapi` | Rewrite `contracts/openapi.yaml` |
| `make verify-models` | Check model ids when a key is set; otherwise it skips |
| `make smoke` | One live call per configured provider; skips without a key |
| `make eval` | Write the report tables under `eval/results` |
| `make purge` | Delete the local database and image blobs |

`make dev` listens on every interface so a phone can reach it. Set `bonjour = true` in `server/config/default.toml` when you want the Mac to advertise `_mobiclues._tcp` with `api_version` in the TXT record.

While that server is running, the same process serves the API docs:

- Swagger UI at `http://127.0.0.1:8000/docs`
- ReDoc at `http://127.0.0.1:8000/redoc`
- The JSON spec at `http://127.0.0.1:8000/openapi.json`

`contracts/openapi.yaml` is the committed copy of that spec. `make openapi` rewrites it. The wire version in the file stays `1.0.0`. Additive notes are in `contracts/CHANGELOG.md`.

## Reaching the phone

Campus Wi-Fi often isolates clients from each other. Use one of these, and rehearse on the network you will demo on.

1. Tailscale, primary. Install it on the Mac and the iPhone. From the Mac, `tailscale serve` publishes port 8000 with a `*.ts.net` certificate. The phone uses that HTTPS address. Bearer tokens stay on.
2. Same Wi-Fi at home. Bonjour, or the Mac's LAN address, with the iOS local-network permission. This is often blocked on campus.
3. Personal Hotspot. Join the Mac to the phone's hotspot and confirm the phone can open the Mac's `172.20.10.x:8000/healthz`.
4. `cloudflared tunnel --url http://127.0.0.1:8000` if the others fail. The URL is public and changes every run, so do not turn authentication off.

Before a demo: mains power, `caffeinate -dimsu`, Python allowed through the macOS firewall, and `make verify-models` plus `make smoke` within the hour if you are on a live provider. The mock provider is one config change away if the venue network fails.

`/healthz` and `/v1/meta` are the connection check. Everything else needs `Authorization: Bearer`.

Corpus claims are sourced from public heritage pages and still need a human to read them before they are treated as final. Face photos for a live detector run belong in `eval/private/` and are not committed.
