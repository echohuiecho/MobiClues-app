# ADR 026 — Independent understanding and photo privacy

Accepted 3 December 2026. Applies to new tutoring turns using [tutoring-v4](../../server/app/agents/prompts/tutoring.v4.toml).

The MobiClues paper gives the Knowledge Checker two or three opening probes, a private diagnosis with rationale, and later reassessment from dialogue and discovery. Figure 3 illustrates support changing with the learner’s understanding. The following evidence rules implement that design. The precise thresholds and privacy checks are app decisions.

## How assistance affects the diagnosis

Pair each displayed question with the learner’s actual reply. Record correctness separately from the learner’s contribution. The private decision includes the supplied help, a learner quotation, what the learner added, and the proposed and effective labels and rationales.

| Evidence | Interpretation |
| --- | --- |
| A guess, uncertainty or repetition with no relevant addition | No demonstrated understanding from this answer |
| A useful partial connection or correct work that depends on a supplied method | Assisted or partial understanding |
| The learner explains a principle or applies it beyond the support, with evidence in their own words | Independent evidence, even if the question included a hint |

The server checks quotations against the paired answers and discounts copied wording. A supported probe needs explicit attribution of the help before it can count as independent. A historically replaced question cannot establish independence. The highest opening label requires a model recommendation, correct independent explanation and application, and no unresolved major misconception. Older two-probe sessions missing one of those stages can demonstrate transfer in discovery. Meaningful but incomplete evidence retains scaffolding. A learner can recover from an initial “I don't know.”

For example, drawing equal rows after the tutor supplies two portions per family shows useful progress. A learner who cannot yet explain why comparing the rows checks fairness still needs support. Invite them to choose a fresh example and predict what their representation will show.

Later rounds use normal dialogue, item choices, learner notes, fusion and debrief. The model must identify two distinct pieces of new independent evidence for promotion. The server checks excerpts against current learner contributions, limits movement to one level and requires evidence of independent transfer for the highest level. A score alone cannot trigger promotion. Semantic judgments still depend on the model. No extra quiz is added.

## Photo suggestions

The shared instructions and private reviewer apply to probes, replies, peer voices and reflections. They redirect sensitive suggestions to ordinary objects on a clear background. A [server check](../../server/app/safety/photo_advice.py) also catches common English and Chinese identifiers, familiar sensitive objects and short endorsements of a learner’s risky suggestion. The app checks fallback wording and filters older learning chat messages on read. These conservative checks can replace harmless mentions and cannot guarantee recognition of every paraphrase.

The closing Reflection Agent may name the revealed artifact. One additional private review call checks the closing question for privacy, with a fixed reflective question available if rejected. This adds a small inference cost at reveal. Existing image validation remains in place. No historical assessment is rewritten.

## Verification

The [original conversations](../knowledge-checker-live-test.md) used v3. The [offline regression cases](../../server/tests/test_tutoring_calibration.py) cover the two uncertain learner examples, independent transfer after hints, unsupported quotations, later promotion, unsafe suggestions despite reviewer approval, and safe alternatives. They simulate provider decisions.

The [live Luna comparison](../knowledge-checker-v4-live-comparison.md) confirmed both original diagnosis corrections on identical dialogue. No displayed reply encouraged a sensitive photo. Four of six follow-ups lost a useful refusal and safe alternative during review. The report distinguishes the drafts from what learners actually saw.

Redeploy the API to activate the change. The existing JSON decision records hold the extra evidence. The mobile contract and Supabase schema are unchanged.
