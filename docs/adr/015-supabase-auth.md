# ADR 015: Players sign in with Supabase Auth

Date: 2026-11-29
Status: Accepted

## Context

The server issued its own 30-day JWTs, from a device id ("Explorer" accounts) or a display name and password stored as a hash in `public.users`. The project now keeps everything else in Supabase, and we want accounts there too.

## Decision

- **Email and password.** Players sign in with an email address, not a display name.
- **The phone talks to Supabase Auth directly.** The app uses `supabase-js` with the public anon key, keeps the session in SecureStore, and refreshes it itself. It sends the Supabase access token to the MobiClues server as `Authorization: Bearer`.
- **The server only verifies.** It checks tokens against the project's JWKS (ES256), with issuer, audience, expiry and 60 s of leeway. A legacy HS256 secret is optional. The Supabase user id is `public.users.id`, and the row is created on the player's first request.
- **Only MobiClues accounts get in.** A token must carry `app_metadata.mobiclues` = `player` or `admin`. Only the service-role key can set it, so self-registered accounts are refused even when public sign-ups are on. Admins create players through `POST /v1/admin/users`, which calls the Auth Admin API.
- **The first admin** is created at start-up from `MOBICLUES_ADMIN_EMAIL` / `MOBICLUES_ADMIN_PASSWORD`.
- **No more Explorer accounts.** `POST /v1/auth/device` and `POST /v1/auth/login` answer `410 GONE`, and the app's account switcher is removed. This is a deliberate breaking change to the contract, recorded as 1.1.0 in `server/contracts/CHANGELOG.md`.

## Consequences

- The phone depends on Supabase Auth as well as the MobiClues server. Sign-in works even when the game server is down, but play doesn't.
- Supabase features such as password reset emails can be added on the phone later without server changes.
- `MOBICLUES_JWT_SECRET`, `users.password_hash`, and the server's password hashing are no longer used. The column stays, so no migration is needed.
- Tests use a fake Supabase Auth (`server/tests/auth_support.py`) that serves a JWKS and the admin API and mints real ES256 tokens. Live checks against the real project passed: token verification, refusal of a self-registered account, admin-created players signing in, and the retired routes.
