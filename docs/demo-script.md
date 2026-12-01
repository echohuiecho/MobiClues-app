# Demo script

Rehearse this on the network you will use, against the hosted App Platform server or a local one from `docs/setup.md`. If the venue network fails, switch `server/config/default.toml` to the mock provider. Do not tag a release and do not push as part of this rehearsal.

## Three rounds

1. Complete onboarding and the consent choice, then sign in with a provisioned account.
2. In Chat, select **New learning session**, select **History** (preselected when it is the only published track), and tap **Start learning session**. Read the opening riddle and answer the tutor's probing questions.
3. **Round 1.** Photograph three different objects that express different ideas about the riddle. Compare their conceptual, cultural and visual relevance scores. Discuss the latest clue with the tutor, select two inventory items and predict what their fusion will show.
4. **Round 2.** Fuse the planned pair. Attach the fused item in multimodal chat and ask which detail supports the hypothesis. Invite the simulated peers if desired, then debrief the clue.
5. **Round 3.** Test a revised idea by creating or fusing an item. Discuss the result, close the round and submit a final inventory item. Read the hidden artifact reveal and the Reflection Agent's closing question.

The legacy command-line rehearsal in `server/scripts/play_session.py` exercises the older capture-and-guess flow.

## Selfie

Photograph a face. The phone should refuse it. If a photo still reaches the server, it returns `422 FACE_DETECTED` and `ai_calls` gains no row for that turn. Say that the check ran on the server before any model call.

## Fault rollback

1. `curl -X POST localhost:8000/v1/dev/fault -H 'content-type: application/json' -d '{"stage":"mid_commit"}'` with a bearer token while `MOBICLUES_ENV=dev`.
2. Submit a photo. The turn returns 500.
3. Show that the round number, the inventory count, and the message count are unchanged.
4. Submit the same photo with the same idempotency key. It succeeds.

The dev fault route answers 404 when the server is not in dev.
