# Contract changelog

## Reviewing a discovery in chat

During discovery, a message with omitted or null `action` reviews the latest unreviewed clue when the learner sends plain text or attaches that discovery. The server includes the latest item and records a debrief without spending an optional question. Attaching an older item still starts an item discussion. Clients can send an explicit `question` to ask separately. The wire schema is unchanged.

## Adaptive opening probes

The teacher artifact response and patch accept an optional `pedagogy` object with the topic, objectives, concepts, approved context, restricted facts and three fallback questions. The learner API continues to deliver one probe per exchange.

## Teaching annotations

Educators can read message-keyed inline tags for a learning session in their library with `GET /v1/admin/sessions/{session_id}/teaching-annotations`. The response contains short display labels and interpolation values.

## Track assignment settings

Admins can list published target choices with `GET /v1/admin/learning-tracks` and set a track-wide policy with `PUT /v1/admin/learning-tracks/{track}/assignment`. Send a published `fixed_artifact_id` or null for automatic assignment. The learner continues to start sessions with only a track.

## Learning session library

Learning clients can opt into concurrent sessions with `multiple_sessions` on start. GET /v1/sessions lists the learner’s sessions. PATCH and DELETE /v1/sessions/{id} rename and remove one. The inventory endpoint accepts an optional session_id. Existing start requests retain single-session behavior.

## Learning session terminology

Endpoint descriptions, error messages and examples now refer to learners, learning sessions, tracks and item relevance. Paths, field names, enum values and error codes retain their existing wire format.

## Opening riddle and discovery clues

New artifact drafts use one opening riddle in `clue_ladder[0]`. The admin API still accepts historical multi-entry arrays. New turn and session responses use a fixed compatibility value of 1 for `Clue.level` and `Session.clue_level`. Use `round_no` for round progress and the item score and tier for relevance.


## Three-photo discovery and fusion planning

An optional pair of item IDs (`planned_pair_ids`) on a Round 1 close message records the learner's fusion plan. Round 2 session responses return that pair when supplied. Round 1 closure requires three accepted photos and a debrief of the latest clue.


## Full tutoring prompts

New learning sessions open with three probes covering recall, concepts, and application. Existing openings retain their stored questions. Final submission returns the Reflection Agent's closing question in the existing `reflection_prompt` field and chat history. A retry returns the original reveal.

## Unreleased · curated retrieval

Educator artifact drafts accept a cited `reading_text` and return their current `indexed_revision`. Publishing a History target indexes its passages and reveal image. Educators can preview published images by track and description with `POST /v1/admin/corpus/images/search`. The track picker reads `GET /v1/learning/tracks`. Learning sessions pin the published track and target versions privately.

## Unreleased · tutoring memory

Starting a session with `workflow: "learning_v1"` opens two diagnostic questions. Learning sessions return phase, counters, debrief status and round-close eligibility in `learning`. Session chat accepts `action`, optional `peers` and `reflection`, and an optional expected `session_version`. Responses and history include learner-visible `entry_type` and `peer_number` when applicable. An omitted workflow uses the legacy session contract.

## Unreleased · learning discovery

Learning capture accepts an optional `learner_note` inside multipart `meta`. Fusion accepts the same field in its JSON body. Learning items include their session, round, attributes, note, fusion contributions and original clue in `discovery`. Active learning inventory is scoped to its session.

`POST /v1/sessions/{id}/final-submission` takes `item_id`, `If-Match` and `Idempotency-Key` and returns a reveal with `submitted_item_id` and `reflection_prompt`. A learning session unlocks its reveal after final selection in round three.

## 1.2.0 — 2026-11-29

**Breaking, by decision (ADR 016):** `POST /v1/admin/artifacts/{artifact_id}/image/generate` and its `ImageGenerate` body are removed. Admins set an artifact's picture by upload (`PUT …/image`) or link (`POST …/image/link`). `image_prompt` stays on artifacts, and the author agent still drafts it, but nothing uses it to draw. Fusion turns still return a generated picture, drawn by the configured image provider. The local `mlx` provider (Qwen and Flux) is gone from the server.

## 1.1.0 — 2026-11-29

Sign-in moves to Supabase Auth. The phone signs in with email and password through supabase-js and sends the Supabase access token as `Authorization: Bearer`. Every authorised route accepts only these tokens. The server's own tokens are no longer valid.

- **Breaking, by decision (ADR 015):** `POST /v1/auth/device` and `POST /v1/auth/login` are deprecated and answer `410` with code `GONE`. Device ("Explorer") accounts are gone.
- `GET /v1/auth/me` returns the player for the token. The player row is created on first use.
- `POST /v1/admin/users` now requires `email`, and `password` must be at least 6 characters. It creates a confirmed Supabase Auth account. A taken email is `422`.
- An account is accepted only if an admin made it: `app_metadata.mobiclues` is `player` or `admin`. A self-registered account gets `401`.
- New problem code `GONE`.

The wire version stays `1.0.0` for compatible clients; the minor version marks the auth change.

## 1.0.12 — 2026-11-23

The spec now names each route, documents bearer auth, and lists the `401`, `403`, `404`, `409`, and `422` problem bodies the server already returns. No new paths or fields. The wire version stays `1.0.0`.

## 1.0.11 — 2026-11-23

Additive `GET /v1/players/{friend_code}/items` lists another player's active items as `id` and `title`. An unknown code is `404`. The caller's own code is `422`. Discarded items are omitted. Trade responses may include `offered_title` and `requested_title`. `POST /v1/trades` is unchanged, and a missing `requested_item_id` is still a gift.

## 1.0.10 — 2026-11-23

Additive `POST /v1/auth/login` signs in with a display name and password and returns the same auth token as device sign-in. A wrong name or password is `401`. Additive `GET /v1/auth/me` returns the signed-in user. Additive `POST /v1/admin/users` creates a player and requires an admin; a duplicate name is `422` and a non-admin receives `403`. `POST /v1/auth/device` is unchanged. User responses do not include a password.

## 1.0.9 — 2026-11-23

Additive score tier `U` (Uncertain). A capture that names a published corpus artifact other than the hidden one receives `U` instead of a rarity. Existing tiers are unchanged. Capture wins now start above aggregate 6.0 when the title matches.

## 1.0.8 — 2026-11-22

Additive optional `difficulty` (`easy` or `hard`) on a session start request, a session, and a revealed artifact card, and on the admin artifact create, edit, and read models. Easy draws from a corpus of everyday objects. A start request without `difficulty` keeps the original heritage corpus, so existing clients play Hard as before.

## 1.0.7 — 2026-11-22

Additive `DELETE /v1/items/{id}` throws an owned item away for good. The item leaves the inventory list and can no longer be opened, fused, traded, or attached in chat. Open trades that mention it are cancelled. Existing get and list routes are unchanged for items that remain.

## 1.0.6 — 2026-11-22

Additive `item_id` on a chat message. Additive routes `POST /v1/messages` and `GET /v1/messages` ask the tutor about an inventory item when no expedition is open. Session chat is unchanged and may also carry `item_id`.

## 1.0.5 — 2026-11-22

Additive `role` on a user (`user` or `admin`, default `user`). Additive admin routes under `/v1/admin/artifacts` to draft, edit, attach an image, publish, and delete an artifact. A non-admin receives `403` with code `FORBIDDEN`. Existing play, inventory, and profile routes are unchanged.

## 1.0.4 — 2026-11-21

Additive `score_parts` on an item. Each part is the overall photo or one named component, with the existing score and whether that part was the one counted. `score` remains the counted card.

## 1.0.3 — 2026-11-21

Additive route `GET /v1/sessions/active`. It returns the open expedition, or 404 when there is none. Session responses may include `current_clue`, the clue for the round that is about to be played.

## 1.0.2 — 2026-11-20

Additive routes, off unless enabled or only present in dev: `POST /v1/sessions/{id}/quiz`, `GET /v1/sessions/{id}/progress`, `GET /v1/artifacts/{id}/image`, and `GET /dev/metrics`. Fields the iPhone already decodes are unchanged.

## 1.0.1 — 2026-11-20

The Mac server now writes this file from `make openapi`. Paths and fields the iPhone already decodes are unchanged. `POST /v1/dev/fault` is additive and only answers when the server is running in dev.

## 1.0.0 — 2026-11-19

Client mirror of Megaplan 2, section 7, and the models in Megaplan 1, section 5.
The Mac server replaces `openapi.yaml` when it runs `make openapi`. Until that file exists, this copy is the contract the iOS app decodes. Field names match the published payloads.

Two shapes were described in prose rather than shown as JSON, and are fixed here so both sides share them:

- `GET /v1/items/{id}` returns the item fields plus `scores` (each with `session_id` and `scored_at`) and `parent_items`.
- A `SESSION_ACTIVE` problem may include `session_id`, the active session to open.
- `POST /v1/auth/device` accepts `device_id` and `display_name` and returns `token` and `user`.
