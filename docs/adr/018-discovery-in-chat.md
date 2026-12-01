# ADR 018 — Discovery within the tutoring conversation

Chat is the session entry point. The learner can see the round and latest clue, open the camera, compare scored discoveries, select a fusion pair and debrief the result within the conversation. Inventory retains card inspection and final selection. Profile retains settings and educator tools.

The paper supplies the tutoring, discovery and debrief cycle. The three-photo minimum is a study design choice. After the opening diagnosis the learner photographs a first hypothesis, a contrasting example and an object that supplies a missing feature. Three distinct objects offer three possible pairs. Photos four and five are available for further comparisons. Only accepted captures count. Identical sanitized images cannot fill additional Round 1 slots.

After debrief the learner chooses two items and predicts what their fusion will show. The normal chat close action persists the prediction in the transcript and the two IDs in assessment evidence. Round 2 restores the proposed pair and allows revision before fusion. Round 3 offers capture or fusion followed by debrief and final submission.

Each learning action enters the round graph through the existing HTTP endpoint. Discovery and tutoring share the committed session round, inventory, clue and dialogue in Supabase. Each action remains an independently retriable turn. Earlier clients can close a qualifying round without submitting a pair.

Educators write one opening riddle per artifact. Chat shows the current round and clue text. Each discovery receives its own relevance score and tier. Clue history lists incremental clues in collection order and keeps notes with their discoveries. Older clients receive a fixed value of 1 in the required numeric clue fields.
