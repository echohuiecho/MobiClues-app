# ADR 024 — Adaptive opening probes and artifact secrecy

Figure 3 of the MobiClues paper opens with a question about a familiar practice. The Knowledge Checker diagnoses prior knowledge of the surrounding topic. New sessions use the paper's three-question sequence. Older two-question sessions finish after their second answer. Later rounds reassess from dialogue and discovery actions.

## What the learner sees

Each exchange produces one question. Recall invites experience. The conceptual probe builds on the first reply, using an everyday example if the learner is unsure. The applied probe asks for transfer to the learner's surroundings. A guess invites evidence. Only final submission authorizes the reveal and its closing reflection.

The server records the displayed probe, expected points, support flag, position and source revision. Assessment uses the displayed wording and treats supplied hints as assistance. Teacher annotations show the probe type and position.

## What teachers configure

In the artifact editor, check the Knowledge Checker fields against the cited reading before publishing. Describe the topic, objectives, prior concepts and an approved teaching passage. Supply one fallback question per stage. Enter private phrases one per line. A line such as `place + material` protects their combination across tutor messages. Add translated names and alternate spellings to aliases.

The [History guides](../../server/corpus/sources/history/pedagogy.yaml) cover the three existing targets, including previously published revisions. Other older artifacts start with their track and riddle until an educator publishes a guide. New drafts include editable suggestions. Publication snapshots the guide in the existing private corpus document. A running session uses its assigned revision.

## How disclosure checks work

The Knowledge Checker receives the teaching passage and dialogue. The Answer Generator can use the private reference and gated evidence. The scorer retains its private target profile. Simulated peers and active reflection receive conversation context. The revealed reflection may name the target.

One additional private model call reviews each proposed probe or batch of active tutor, peer and reflection messages. It checks relevance, indirect identification and confirmation of guesses. It uses the configured tutor provider and budget. Deterministic checks cover normalized names, aliases, identifiers, private labels and configured facts across the pinned track. Rejected messages use checked fallbacks. A failed review call leaves the turn available for retry. Ordinary comparative examples remain eligible for retrieval.

Active history and retries mask older tutor messages that match the deterministic rules. Original study records retain the original text. Treat sessions where a learner already saw an answer as exposed when analysing prior knowledge. Semantic review can miss indirect hints, so include newly observed identifying phrases in the teacher rules.

## Rollout

Deploy the server first. Existing History publications use the bundled guides immediately. The database stays at revision 013. Ship the mobile update for the teacher editor. Reopen an active chat to refresh its transcript. Use a fresh session for an uncontaminated demonstration.
