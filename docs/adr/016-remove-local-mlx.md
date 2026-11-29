# 016: Remove the local MLX models and the admin generate route

Status: accepted, 2026-11-29

## Context

The Mac server could run Qwen-VL (photo reading) and FLUX (pictures) on Apple Silicon through MLX (`mlx-vlm`, `mflux`). Admins could also draw an artifact picture with `POST /v1/admin/artifacts/{artifact_id}/image/generate`. The server now runs on DigitalOcean App Platform with OpenAI, and development happens on Windows, where MLX cannot be installed. The MLX code, its worker processes, the warm-up at start-up, and the `local` dependency extra were unused weight.

## Decision

- Remove the `mlx` provider: `mlx_local.py`, `mlx_vlm_worker.py`, `mlx_flux_worker.py`, `scripts/pull_models.py`, their tests, the `local` extra, and the `mlx_text`/`mlx_image` config keys. A config that still names `mlx` fails with `503 AI_UNAVAILABLE`.
- The committed config points every role at `mock`. Hosted, `MOBICLUES_PROVIDERS=openai`.
- Remove the admin generate route, its `ImageGenerate` body, and the app's FLUX prompt field and Generate button. This is a breaking change by decision (contract 1.2.0). Admins set pictures by upload or link.
- Fusion pictures stay. They are drawn by the configured image provider (`gpt-image-2` with OpenAI). `image_prompt` stays on artifacts.

## Consequences

There is no offline model fallback any more; `mock` is the offline mode. Older ADRs (001, 002, 008) mention MLX and FLUX as they were at the time.
