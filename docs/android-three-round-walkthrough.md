# Android walkthrough of the Rhind learning session

3 December 2026 · Engineering verification · Contains the hidden answer

## Recorded outcome

**Completed all three rounds.** The final Android recording follows one new session from the library to the reveal and back to the completed session card. Both silent MP4 files are in the local Downloads folder. The full version preserves the waits and retries. The short version samples fewer frames during waits.

| File | Duration |
| --- | --- |
| `MobiClues-Android-short.mp4` | 4 min 23 sec |
| `MobiClues-Android-full.mp4` | 16 min 25 sec |

| Round | What the learner did | Observed result |
| --- | --- | --- |
| 1 | Answered three probes, imported four photos, compared the last two clues in ordinary chat and predicted a way to check equal shares. | All three optional questions remained. The learner entered Round 2 with the keyboard open. |
| 2 | Fused the planned calculator and handwritten page, then discussed the result. | Paper Scientific Calculator scored 4.0/10 (R). Its conceptual, cultural and visual scores were 6, 3 and 1. The learner advanced to Round 3. |
| 3 | Fused the handwritten page with the napkin, reviewed the result and submitted it from Inventory. | Arithmetic Paper Napkin also scored 4.0/10 (R), with facets 6, 0 and 4. The app revealed the Rhind Mathematical Papyrus, displayed the closing reflection and marked the session completed. |

**Reliability remains a concern.** The opening assessment recovered automatically after a long wait. The napkin, handwritten page and calculator needed manual retries after HTTP 502 responses during item creation. The recording includes these retries. Each accepted photo appeared once. The provider audit groups several failure types under `schema_error`, so the exact upstream cause of each 502 remains unconfirmed. A separate preliminary run needed an emulator port-forwarding repair. The final run used the emulator's host address throughout.

The live run used GPT-5.6 Luna for tutoring, creation and fusion text, GPT Image 2 for rendering, and GPT-5.6 Terra for scoring. The reveal included an awkwardly formatted list of item names and scores in the generated reflection. The two fusions tied and the reveal listed the earlier fusion as the best item even though the learner submitted the later one.

## Why the original session stayed in Round 1

The walkthrough showed the learner collecting three photos, reviewing a clue, then adding a fourth photo. Each new discovery needs a fresh debrief. Ordinary replies counted against the optional question allowance, even when the learner was discussing the latest clue. The separate debrief request timed out with HTTP 504. The stored round still had four photos, three questions used and no completed debrief for the newest clue.

The first ordinary reply after a discovery now reviews that discovery. Attaching the latest item works too. An explicit question or discussion of an older attachment keeps its own meaning. The review remains available when all three optional questions have been used.

After at least three photos and a review, tap **Choose two items for Round 2**, pick two photos, write a prediction and tap **Start Round 2**. An optional fourth or fifth photo requires reviewing the new evidence. A low score never blocks progression.

The Android emulator exposed another blocker. Opening the keyboard could detach the prediction sheet inside the scrolling transcript. Text then went into the chat composer. The sheet now lives outside the list. In the recording the prediction stays in the field, the start button remains above the keyboard, and Round 2 opens with the selected pair already checked.

The mobile client retries a gateway 504 with the original request key. It gives in-progress turns a separate polling allowance and offers a same-key retry if the wait expires. This covers lost responses when the server can finish or replay the turn. A stopped server worker can still require recovery.

## Why all four scores were zero

The original database rows contained genuine zeroes. Each private assessment reported a missing reference. The prompt builder removed text starting at the first mention of an item tag, which appeared in the instructions well before the submitted item. This also removed the private target and calibration material.

Scorer v4 fills explicit reference fields and reads the submitted item from a separate JSON message. Creation and fusion remain blind to the target. The paper's scoring weights remain 50% conceptual, 25% cultural and 25% visual. The server rounds once to one decimal place. Zero remains a valid score.

| Supplied photo | Conceptual | Cultural | Visual | Original | Live rerun | Tier |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 1 · Printed napkin | 0 | 0 | 2 | 0 | 0.5 | N |
| 2 · Handwritten division | 6 | 0 | 2 | 0 | 3.5 | R |
| 3 · Scientific calculator | 6 | 1 | 0 | 0 | 3.3 | R |
| 4 · Laptop keyboard | 2 | 0 | 0 | 0 | 1.0 | N |

The handwritten example both records and demonstrates arithmetic. The calculator shares the mathematical function. The napkin has little beyond a surface with printed marks. These are observed scores from the final recording. An earlier run gave the same ordering, with 0.3, 4.0, 3.3 and 1.3 respectively. The exact values can vary between generations.

## Test setup

The Android 15 emulator ran the Expo debug app against local FastAPI, an isolated PostgreSQL database behind the test Supabase Data API transport, test authentication and local image storage. The test used the published History corpus snapshot and live OpenAI models. The phone imported the supplied images through the Android picker. This covers JPEG preparation, upload and scoring. Physical camera hardware and the deployed DigitalOcean gateway were outside the run.

An initial upload returned HTTP 415. Delayed file operations reproduced an empty upload in tests. The app now waits for JPEG writes, outbox copies and state-file moves before using the results.

## Regression checks

- The prompt test checks the selected title, reference, all three facets, calibration example and separate item input. An empty profile fails before scoring.
- The three-round server test exhausts the optional questions, reviews the latest photo through ordinary chat, checks the planned pair and reviews an attached fusion.
- Mobile tests delay file writes and copies, inspect the serialized multipart body, simulate a gateway 504 followed by repeated pending responses, and check the retry limit.
- For an Android regression check, open the pair picker with four items, select two, focus the prediction field, type a sentence and tap **Start Round 2** with the keyboard still open. Verify the full sentence appears once in the plan and the same pair is selected when opening fusion.
- Server checks passed with 197 tests in the compatibility suite and 191 through the Data API test transport, with six skips in the latter. Mobile type checking and 123 tests passed. Expo lint reported four warnings and no errors.

## Release

Redeploy the server and rebuild the mobile app. No Supabase migration is needed. Existing scores and historical clues are unchanged. Start a new Rhind session to compare all four photos under the corrected scorer. Exclude the affected legacy scores from comparisons of learner performance.
