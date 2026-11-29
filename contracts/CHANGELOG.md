# Contract changelog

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
