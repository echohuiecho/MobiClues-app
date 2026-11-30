# MobiClues three-round implementation plan

Status — in progress, 30 November 2026. Scope covers the Expo app, FastAPI, the shared contract, and Supabase Postgres in development and production. The current four-tab UI is the design baseline. The paper defines the learning cycle and the implementation notes specify the round rules.

## Fit the learning cycle into the current UI

Keep the tab order, entry screen, retro typography, palette, card grid, chat bubbles, sheets, and camera flow. Use the current UI to make the next required action clear. All four tabs read the same server-confirmed session and round.

| Existing surface | Adaptation |
| --- | --- |
| Play | Start or resume the expedition here. Keep the theme picker for supported learning tracks. Remove Easy/Hard selection, badges, and copy. Use the existing round HUD for the riddle, round out of three, and the next action. Link directly to Chat for probes or debrief, and Inventory for fusion. Keep camera capture and the reveal overlay here. |
| Inventory | Keep the gallery, filters, item details, parent links, and two-item fusion tray. Scope the learning inventory to this session. Show the clue tier and change from the previous creation. Provide a “Discuss in Chat” action that selects the item and opens the existing composer. Enable final item selection after round three. |
| Chat | Keep the timeline, composer, and attachment picker. Use them for probes, free-text questions, item discussion, debriefs, and optional reflection or simulated peers. Add links back to the camera and gallery when needed. Show the remaining optional questions beside the composer. Replace the early guess action in a learning session with a link to final item selection when eligible. |
| Profile and admin | Keep sign-in, consent, settings, diagnostics, and educator access. Remove difficulty from artifact authoring and lists for the new workflow. Keep friend codes and human trades outside the study flow. Simulated peer voices are labeled in Chat. |

Example walkthrough. Start in Play, answer the opening probes in Chat, then return to Play to capture two photos. Open either Inventory card in Chat to debrief the clue. In round two, use the existing fusion tray and discuss the result from its detail screen. After round three, choose the final item in Inventory, see the reveal, and open the closing reflection in Chat. Switching tabs or reopening the app must preserve round, allowances, items, and conversation.

## Session rules

- Start one active session per participant, with one assigned artifact, an empty inventory, and a fresh learner model. Balance assignments across study participants within the selected track.
- A turn is one learner action and its committed outcome. Each of the three rounds supports up to five accepted photos, one successful fusion, and three optional free-text questions. Required probe answers, item discussions, and debriefs are exempt from the optional-question allowance.
- Round one opens with two or three probes and an initial assessment. Require at least two accepted photos. Round two requires a fusion. Every round requires a discovery action, clue debrief, and knowledge re-assessment before advancing. Later rounds use the prior assessment.
- Round three ends in final item submission, reveal, and a closing reflection prompt. During play, a correct guess or high score is an opportunity for discussion. Only final submission unlocks the reveal.

## Database migrations

[Revision 008](../supabase/migrations/20261130000100_learning_sessions.sql), [revision 009](../supabase/migrations/20261130000200_session_discovery.sql), [revision 010](../supabase/migrations/20261130000300_tutoring_memory.sql), and [revision 011](../supabase/migrations/20261130000400_curated_retrieval.sql) are implemented. Each later revision adds a timestamped Supabase migration, advances the schema stamp, and updates the models and offline compatibility tests. The app uses the Supabase Data API in all environments.

| Alembic revision and Supabase file | Changes |
| --- | --- |
| 008 · `20261130000100_learning_sessions.sql` | Map a pseudonymous participant ID to the verified account. Mark existing sessions as legacy. Add workflow version, session rounds unique by session and number, phase, counters, and a snapshot with current assessment reference, latest clue, and committed turn sequence. Check existing active-session conflicts before enforcing one active game per participant. |
| 009 · `20261130000200_session_discovery.sql` | Add session and round provenance to new items, structured attributes, learner note, and fusion contributions. Keep the two parent references and private image reference. Version scoring policies and artifact profiles, link clues to scores, and enforce one final submission per session. Validate same-session ownership for attachments, fusion parents, and final selection. |
| 010 · `20261130000300_tutoring_memory.sql` | Extend turns with typed learning actions and round references. Extend messages with learner-visible entry types and simulated peer attribution. Order append-only events within each session. Add assessment history with level, rationale, misconceptions, and evidence references. Store structured agent decisions with turn, node, prompt version, and retrieval evidence. Link model executions to existing `ai_calls`. |
| 011 · `20261130000400_curated_retrieval.sql` | Keep versioned tracks, scoring profiles, sources, and citable passages in Supabase. Pin corpus and profile versions at assignment. Use Qdrant Cloud for track-scoped passage and image vector search. Link vectors to versioned source records and private Supabase Storage image keys. Exercise retrieval with the three History targets. |

Use existing [models](../server/app/db/models.py), events, messages, scores, and item IDs where they already represent the data. Populate historical provenance only when the originating turn proves it. Preserve legacy scores, guesses, inventory, trades, and transcripts under their original workflow. Keep historical learner diagnoses absent. Enable RLS, grant new tables to the service role, and keep the existing server-only Data API RPC. Retain the private image bucket, photo sanitization, and rejection logging rules.

## Tutoring and discovery

The tutoring graph uses the full T0–T7 templates in [tutoring.v2.toml](../server/app/agents/prompts/tutoring.v2.toml). Each call receives the shared context and its role instructions. The closing submission runs the Reflection Agent in revealed mode against the selected item, the learner’s path and their last assessment. The reveal and Chat display the same committed question. A failed generation leaves the third round ready for retry.

Implement a typed LangGraph state for the current round, learner label and rationale, open misconceptions, recent dialogue, inventory IDs, latest clue, and opt-ins. Persist durable state in the application database. Give each model-backed node its own versioned prompt and validated output.

1. The **Knowledge Checker** generates corpus-grounded opening probes, assesses replies, and records one of `NO_KNOWLEDGE`, `SOME_KNOWLEDGE`, or `KNOWLEDGEABLE`. At each round close it reassesses from dialogue, discoveries, and fusion reasoning.
2. **Scaffolding** chooses the support level and strategy. **Gating** then chooses fresh retrieval, reuse of recent passages, or a skip. Only fresh retrieval invokes the **Query Refiner** and the **Retriever**. Retain passage IDs and gate decisions for evaluation.
3. The **Answer Generator** uses those directives, dialogue, evidence, and the attached item's image, description, and lineage to answer or debrief. Redirect unrelated questions and screen learner-visible output for hidden-artifact leakage.
4. **Peer Collaboration** supplies two labeled simulated perspectives on opt-in. **Reflection** invites self-explanation on opt-in during play and supplies the closing prompt at reveal. Internal traces and assessment labels stay in the research record.
5. The **Discovery Engine** uses the supplied v3 Creator and Fusion specifications with target-blind inputs. Render the fused item from its description. The Scorer receives image, text, note, and the private artifact profile. Configure weights of 50% conceptual, 25% cultural, and 25% visual. Round the aggregate to one decimal and map cutoffs 3, 5, 7, and 9 to N/R/SR/SSR/UR. Issue a templated clue and direction of change. Exclude legacy similarity lifts and early-win rules from this scoring policy. Key the cache by all scoring inputs and versions, including the note.

Route model work through the existing providers and record every attempt in `ai_calls`. Verify model IDs and budgets through the project's configuration. Claim the action's idempotency key, read the state, and release the read transaction before model and storage work. Commit the accepted action's outputs, ordered events, counters, snapshot, and replay response together under an in-transaction version check. Failed attempts retain operational accounting without consuming allowances. Replays return the committed response. Apply the same rule to chat, discovery, round closure, and final submission.

The discovery API operates on persisted learning rounds. [The discovery acceptance test](../server/tests/test_discovery.py) starts with an assessed round and supplies the round-three handoff to verify final selection. Play enrolls a learning session in both live and practice mode and Chat runs the Knowledge Checker transitions. The [three-round tutoring test](../server/tests/test_tutoring_memory.py) exercises enrollment through final selection with mock providers. New History sessions pin their corpus revisions and retrieve citable passages from Qdrant Cloud on the fresh branch. Earlier sessions retain their summary-based lookup. See the [corpus publication workflow](supabase.md#publish-the-history-corpus).

## Compatibility and delivery

1. **Decision and acceptance fixture delivered.** [ADR 017](adr/017-three-round-learning-session.md) records orchestration, difficulty, scoring, round progression, Supabase Auth, and consent. The [offline walkthrough](../server/tests/fixtures/learning_session.json) exercises the [round rules](../server/app/core/learning_rounds.py) before database and API integration. Run it from `server/` with `uv run pytest tests/test_learning_rounds.py`.
2. Rehearse a clean installation and a populated upgrade from 007. Compare historical rows and sample sessions before and after. Provision at least three sourced artifacts in the first supported track, each with a riddle, reviewed scoring profile, and curated passages. Keyboard, mouse, and monitor are candidates if hardware is chosen.
3. Introduce the new flow through additive FastAPI models and routes or explicit workflow selection. Old clients, including clients omitting difficulty, retain their existing semantics. The learning API supplies phase, counters, permitted actions, timeline, and session inventory so the four tabs agree. Regenerate OpenAPI and mobile types with `./scripts/server.ps1 openapi`. Update contract fixtures, changelog, and mobile mock.
4. Wire the existing screens to the learning API. Remove difficulty from new-session selection, resume matching, preferences, admin forms, translations, and reveal copy. Tolerate older stored preferences and preserve legacy API compatibility. Add Traditional Chinese strings for new controls. Reuse privacy sanitization and outbox idempotency keys.
5. Test one full three-round session across tabs with mock providers, then verify on a phone. Cover question exemptions, quota boundaries, attachment ownership, both retrieval branches and evidence reuse, opt-ins, early-reveal prevention, concurrent last-slot requests, failed calls, and retry after a lost response. Restart after the first photo, round-two fusion, and before final submission. Check the same committed phase in every tab and exactly one final reveal.
6. Run `./scripts/server.ps1 check` and `npm run check` in `mobile/`. Exercise the hosted Data API driver as well as direct PostgreSQL and SQLite. Pilot with new sessions while legacy sessions finish on their original workflow. If the pilot is paused, stop new assignments and retain the persisted sessions and migration history.

## Design references

The companion thesis repository stores the source materials under `metacom-2025/paper-3-MobiClues/`. The paper's architecture and session figures describe behavior. The existing mobile screens supply the visual design.

- `mobiclues_tale2026.tex` and `assets/fig-{overview,session,chat}.png` — learning cycle, scoring, state, and illustrative conversations.
- `app/Implementation-details.md` and `app/assets/MobiClues_LangGraph_Orchestration.mmd` — round rules and graph routing.
- `app/prompts/mobiclues_agent_prompts.md` and `app/prompts/{creator,fusion,scorer}_v3.txt` — tutoring roles and discovery inputs and outputs.
