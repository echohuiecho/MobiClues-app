# ADR-005: Admin-drafted artifacts

An account is an admin when its friend code is listed in `MOBICLUES_ADMIN_FRIEND_CODES`. The role is applied on every sign-in, so removing a code demotes the account the next time it signs in. Everyone else stays a user. The friend code and the display name are unchanged.

An admin can ask the author agent to draft an artifact from typed criteria. The draft stays unpublished until the admin reviews it and publishes it. A draft is never chosen for an expedition. The seeded corpus still requires a source for every fact. A generated draft may be saved with no source, and the admin can add sources before publishing.

The picture can come from an https link, an upload, or the server's image model. A link to a private or loopback address is refused. Every model call is written to `ai_calls` after the network call returns, in its own short transaction.
