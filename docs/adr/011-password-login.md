# ADR-011: Password login and admin-created players

The phone used to create a player for any device id. The first screen is now a name and password. An admin creates those players. A second phone can sign in as the same player and share that inventory.

Passwords are stored as a salted PBKDF2-SHA256 hash from `hashlib`. The hash is never logged or returned. `users.password_hash` is nullable, so accounts created by the old device route keep working. `POST /v1/auth/device` stays for those older builds. The current app does not use it for the landing flow.

`POST /v1/auth/login` returns the same token as device sign-in. A wrong name and a wrong password are the same 401. `POST /v1/admin/users` creates a player and requires an admin. A duplicate name is 422. A non-admin receives 403. `GET /v1/auth/me` restores a saved token after the app restarts.

The first admin comes from `MOBICLUES_ADMIN_NAME` and `MOBICLUES_ADMIN_PASSWORD`. On startup, if both are set and that name does not exist, the server creates an admin. It does not reset a password that is already stored. The server address stays in Settings, and the login screen can open that form before the first sign-in.
