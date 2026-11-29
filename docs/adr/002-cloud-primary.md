# ADR-002: Cloud models by default, local models as a fallback

The Mac runs the API and the agents. Inference goes to a cloud provider through `app/providers/`, with Gemini as the intended primary and OpenAI as the second provider. MLX on the Mac is selected by the same config keys when the venue network fails or when the report needs a local comparison.

Model ids, temperatures, and the daily spend cap live in `server/config/default.toml` and `.env`. The committed default is the mock provider so tests and a scripted session need no key. `make verify-models` checks a live id only when a key is present.
