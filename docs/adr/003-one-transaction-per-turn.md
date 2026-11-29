# ADR-003: One SQLite transaction per turn

A turn either stores the item, the score, the clue, the messages, the events, the inventory snapshot, and the session update together, or it stores none of them.

Model calls finish before that transaction opens. SQLite is not held open across the network. The turn row is reserved first, with status `pending`, so a repeated idempotency key can find the in-flight request. If the commit fails, that reservation is marked `failed` in a second short transaction and the same key may be tried again.

SQLite runs in WAL mode with foreign keys on. One worker serves the API. Two turns on the same session: one commits, and the other receives `409 VERSION_CONFLICT`.
