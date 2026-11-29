# Demo script

Rehearse this on the network you will use. Keep the Mac on mains power with `caffeinate -dimsu`. If the venue network fails, switch `server/config/default.toml` to the mock provider. Do not tag a release and do not push as part of this rehearsal.

## Three rounds

1. Open the app. It should find the Mac, or use the Tailscale address from `docs/setup.md`.
2. Accept the consent screen.
3. Start a session on food culture. The hidden target for the rehearsal is the bamboo dim sum steamer. Do not say the name.
4. Round 1. Photograph a basket or a pot lid. Read the curator line, the three scores, and the tutor clue. The clue must not contain the artifact name.
5. Round 2. Photograph something closer, such as a dumpling or a tea cup, or fuse two owned items.
6. Round 3. Attach an earlier item in chat, or take one more photo. Then guess "bamboo steamer". The reveal shows the name, the short history, and the sources.

`python -m scripts.play_session --answer "Bamboo dim sum steamer"` plays the same three captures from the terminal when the server is already running.

## Selfie

Photograph a face. The phone should refuse it. If a photo still reaches the Mac, the server returns `422 FACE_DETECTED` and `ai_calls` gains no row for that turn. Say that the check ran on the Mac before any cloud call.

## Fault rollback

1. `curl -X POST localhost:8000/v1/dev/fault -H 'content-type: application/json' -d '{"stage":"mid_commit"}'` with a bearer token while `MOBICLUES_ENV=dev`.
2. Submit a photo. The turn returns 500.
3. Show that the round number, the inventory count, and the message count are unchanged.
4. Submit the same photo with the same idempotency key. It succeeds.

The dev fault route answers 404 when the server is not in dev.
