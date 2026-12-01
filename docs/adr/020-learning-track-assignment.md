# ADR 020 — Assign a hidden artifact when a learning session starts

Learners choose a subject in **Chat → Learning sessions → New learning session**. The app lists tracks with published readings and preselects the sole available track. Starting opens the first probing question and the opening riddle. The library remains the place to resume, rename and delete sessions.

Educators use **Settings → Educator tools → Learning tracks** to see published targets and choose an assignment policy. Automatic assignment first minimizes the learner’s previous encounters, then total assignments, then uses the stable artifact ID to break ties. Encounters include open, completed and deleted learning sessions. To run a common activity, select one named target and save. This applies to every learner starting that track. Restore **Automatic assignment** to resume rotation.

The server snapshots the target revision and the full set of published track revisions when creating each session. This lets discovery score against one target while the tutor can retrieve comparisons from the wider track. Changing the policy or republishing a reading affects future sessions. Learner track selection and library responses omit target identities.

Apply [Supabase migration 013](../../supabase/migrations/20261201000200_track_assignments.sql), deploy FastAPI, then release the mobile build. Published History readings and Qdrant vectors carry forward. With no saved educator choice, each track uses automatic assignment.
