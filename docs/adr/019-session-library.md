# ADR 019 — Multiple learning sessions in Chat

A learner can create a session, reopen its conversation, rename it, or delete it from the Chat library. Each session has its own hidden artifact assignment, dialogue, learner state, rounds, inventory and pending photos. The learner can revisit the conversation after final submission.

Revision 012 adds optional titles, a deletion timestamp and an opt-in for multiple sessions. The mobile app sends the opt-in when starting a learning session and supplies the selected session ID when loading inventory. Existing sessions appear in the library under their track and start time. Older clients retain single-session start behavior and can request the most recently started active session.

Deletion removes the session from learner-facing queries and discards its inventory items in the same commit. The server retains research and audit rows with their original foreign keys. The deleting device also removes the session’s queued photos and associated clue notes.

Apply the [Supabase migration](../../supabase/migrations/20261201000100_session_library.sql) before deploying the server, then release the mobile build.
