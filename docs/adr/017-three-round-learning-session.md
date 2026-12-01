# ADR 017 — Three-round learning sessions in the existing mobile UI

Accepted for implementation on 30 November 2026.

[ADR 018](018-discovery-in-chat.md) updates the mobile navigation and Round 1 discovery sequence.

## Session and interface

A learning session has one participant, one assigned artifact, and three rounds. Each turn commits one learner action. The learner starts with an empty session inventory and an unassessed knowledge level. Supabase sign-in and consent continue under [ADR 015](015-supabase-auth.md). Research records identify the learner by a pseudonym.

Play hosts the riddle, round progress, camera, and reveal. Inventory hosts the gallery, fusion tray, and final item selection. Chat hosts probes, questions, item attachments, debriefs, and opt-in simulated peers and reflection. Profile retains settings and educator access. Tab changes and restarts read the same committed session state.

Round one opens with two or three probes and a diagnosis. Each round allows five accepted photos, one successful fusion, and three optional questions. Probe replies, item discussions, and debriefs have their own action types. A round closes after discovery, a debrief of the latest clue, and a knowledge update. Round one requires two photos and round two requires a fusion. Each later round opens with the previous knowledge assessment. After round three the learner submits an item from this session, unlocking the reveal and closing reflection.

## Tutoring and scoring

Use typed LangGraph nodes for knowledge checking, scaffolding, gating, query refinement, retrieval, answer generation, simulated peers, and reflection. Gate each tutoring exchange on its learning purpose. Reuse recent passages or retrieve from the assigned track when evidence is needed. The database holds the session snapshot, dialogue, assessments, and ordered events. Commit successful turn outputs with a version check and idempotent replay under [ADR 003](003-one-transaction-per-turn.md).

The creator and fusion nodes work without the hidden target. The scorer uses the private artifact profile, item image and description, and learner note. Configure the conceptual, cultural, and visual weights at 50%, 25%, and 25%. Round the aggregate to one decimal and assign N, R, SR, SSR, or UR at cutoffs 3, 5, 7, and 9. A score supplies a clue. The final submission controls the reveal.

## Compatibility and rollout

Supabase Postgres is the application database in development and production. Both use the service-role Data API described in [ADR 014](014-data-api-driver.md). This supersedes the local SQLite default in [ADR 013](013-supabase-postgres.md). Apply timestamped SQL migrations before deploying the matching server. SQLite remains an isolated regression fixture for older data.

Select the learning workflow explicitly when creating a session and persist that selection. Existing sessions and existing clients, including requests omitting difficulty, retain the legacy rules. Easy/Hard selection, identity-based score lifts, and early wins apply only to that workflow. The learning UI chooses a track and adapts support from the assessment. This decision supersedes [ADR 004](004-deterministic-orchestrator.md), [006](006-assessor-similarity-lift.md), [008](008-artifact-difficulty.md), and [010](010-uncertain-tier-and-win-floor.md) for learning sessions.

Deliver persistence through paired Alembic and Supabase migrations and expose the workflow through an additive contract. The [implementation plan](../mobiclues-implementation-plan.md) covers the rollout. The [mock walkthrough](../../server/tests/fixtures/learning_session.json) records the expected order of actions and checkpoints ahead of API integration.


## Curated retrieval

Supabase owns the published source text, scoring profile, attribution, private reveal media and session pins. Qdrant Cloud indexes passage and image vectors under immutable revision IDs. The server computes multilingual text embeddings for the tutor and paired CLIP embeddings for educator image search. A publication becomes visible to new sessions after its vector writes and private image upload succeed. Each session keeps the target revision and the set of published revisions in its track. The [publication workflow](../supabase.md#publish-the-history-corpus) covers the History seed and the educator UI.
