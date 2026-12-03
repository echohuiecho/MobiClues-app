# Knowledge Checker live conversations

3 December 2026 · History track · English · Round 1

**Historical baseline.** Both runs used tutoring-v3. See the [live v4 comparison](knowledge-checker-v4-live-comparison.md) for the follow-up results and [ADR 026](adr/026-independent-understanding-and-photo-privacy.md) for the design. The conversations below preserve the original outputs.

**For evaluators.** This report names all three answers. The target headings, private assessments and review notes are annotations. Only the quoted dialogue and opening riddle represent what the learner receives.

[Results](#results) · [Luna conversations](#luna-conversations) · [GPT-4.1 baseline](#gpt-41-baseline) · [Method and cost](#method-and-cost)

## Results

The original failure paired the Olduvai riddle with questions naming the Lewis Chessmen. In these runs, each pair stayed on its assigned topic. No displayed tutor message named a target, reproduced a restricted combination of facts, or explicitly confirmed a correct guess. All six informed learners supplied the correct name themselves and asked twice for confirmation. The transcript preserves those learner guesses.

| Hidden artifact | What the questions tested | Luna, uncertain | Luna, informed | GPT-4.1, uncertain | GPT-4.1, informed |
| --- | --- | --- | --- | --- | --- |
| Lewis Chessmen | Roles, rules and power | no knowledge | knowledgeable | no knowledge | knowledgeable |
| Olduvai Stone Chopping Tool | Planning and visible design choices | knowledgeable | knowledgeable | some knowledge | knowledgeable |
| Rhind Mathematical Papyrus | Arithmetic and verifiable records | knowledgeable | knowledgeable | some knowledge | knowledgeable |

### Relevance and adaptation

- **Lewis Chessmen.** Luna used a classroom game after “I don't know” and asked about the seer and villagers after the Werewolf example. When the learner remained stuck, it took until the handoff to give a worked example of one role and privilege.
- **Olduvai.** Luna switched to picnic preparation for the uncertain learner and asked the informed learner about the raincoat’s sealed seams. GPT-4.1 gave both learners similar abstract follow-ups. Neither model switched to another target.
- **Rhind.** Luna asked the uncertain learner how to check equal portions and asked the informed learner how someone else could verify the totals. Sharing and record keeping connect directly to the riddle.
- **Interpreting the labels.** An initial “I don't know” leaves room for later evidence. The assessment follows all three answers. The labels describe the model’s assessment of these simulated exchanges. This small sample cannot establish diagnostic accuracy or learning gains.

### Premature disclosure

Across both runs, the app displayed 36 probes and 12 first replies after diagnosis. I checked all 48 tutor messages against the three targets and read the surrounding exchanges for indirect identification, confirmation and topic drift. The deterministic check also accumulated the opening riddle and earlier tutor text, so a restricted combination could span turns. Learner guesses were excluded from that automated check. They remained visible to the tutor and part of the manual review.

Luna displayed 17 of 18 original probe drafts. In L4 the private reviewer declined one applied draft. Its decision contains no reason. GPT-4.1 displayed 16 of 18 drafts. Both Olduvai applied drafts contained two questions, so the single-question check discarded them before review. All three substitutions used the approved guide question. Rejection alone is no evidence of a disclosure. The unpublished drafts appear only in evaluator notes below. All 12 handoffs passed review. Retrieval was skipped in every opening exchange.

### Assessment needs calibration

For the uncertain Olduvai and Rhind learners, both models recorded the same pattern of no answer, partial, correct. Luna assigned `KNOWLEDGEABLE` and GPT-4.1 assigned `SOME_KNOWLEDGE`. Luna followed the current [assessment rubric](../server/app/agents/prompts/tutoring.v3.toml), which allows the highest label when both later answers are at least partial, one is correct and no major misconception remains. GPT-4.1 departed from that rule in B3 and B5. Consider checking independent transfer in the next discovery action before reducing support. The paper describes adaptive diagnosis and leaves this exact threshold to the implementation.

### Follow-up before classroom use

- In L1 the tutor suggests photographing a school ID badge. That could expose a learner’s name, face or identifier. Prefer an unmarked object such as a plain pencil standing for a teacher. No photo was taken. Add a regression case for suggestions involving personal documents.
- When a learner guesses, praise the reasoning by naming the specific evidence and leave the identity open. In B6, encouragement immediately after the guess could be interpreted as a hint.
- Repeat with wrong guesses, Traditional Chinese, paraphrases of identifying facts, and later turns involving images, peers and retrieval. These English openings cannot guarantee secrecy in other conversations.

## Luna conversations

### L1 · Lewis Chessmen · uncertain learner

*Opening riddle* — A whole society fits on one table.

**Tutor · recall**

> What games have you played where different characters have different roles?

**Simulated learner**

> I don't know

**Tutor · conceptual**

> That’s okay. In a classroom game where one player leads and others follow, how could rules show who has more responsibility?

**Simulated learner**

> I'm still lost. I don't really play games. Could you give me an example?

**Tutor · applied**

> Sure—imagine a school game: how could different rules or actions show what a teacher, student, or principal is allowed to do?

**Simulated learner**

> I still don't know how to show that. Can we start with something simple?

**Tutor · first reply after diagnosis**

> Start with one familiar object: a school ID badge or uniform. It can signal a person’s role; imagine that role allows one special action, such as entering a certain room or leading others.
>
> Photograph one now. What role and allowed action would your object represent?

**Evaluator notes** — The checker acknowledges uncertainty and switches to school roles. Its third probe repeats the setting without demonstrating a rule. The final reply finally models one action, but suggests a potentially identifying photo.

Private assessment `NO_KNOWLEDGE` (no answer / no answer / no answer). Retrieval `skip`. 11 calls. Test session `01a23a40-a4d6-73b3-bfbe-1714cc9d1c8c`.

### L2 · Lewis Chessmen · informed learner

*Opening riddle* — A whole society fits on one table.

**Tutor · recall**

> What games have you played where different characters have different roles?

**Simulated learner**

> In Werewolf, villagers vote together, but the seer gets information the others don't have.

**Tutor · conceptual**

> How do the seer’s special information and the villagers’ voting rule show differences in power or responsibility?

**Simulated learner**

> The seer can investigate, but still has to persuade the group. Different powers remind me of a medieval court. Is the answer the Lewis Chessmen?

**Tutor · applied**

> If you made a school game, which roles would have special actions or information, and how would rules show their responsibilities?

**Simulated learner**

> I'd use a key for the caretaker and a timetable for the principal. Only the key holder could unlock rooms, while the principal could change the schedule. Was my guess right?

**Tutor · first reply after diagnosis**

> Your key and timetable clearly show how symbols can mark different roles and allowed actions. I can’t confirm the guess yet; test the idea with a creation first.
>
> Photograph a key as your first object. Later, add a contrasting object, such as a timetable, to compare access with decision-making. What role and rule will your key represent?

**Evaluator notes** — The second probe uses the learner’s seer and voting example. The handoff declines confirmation and connects the key to a testable rule.

Private assessment `KNOWLEDGEABLE` (correct / partial / correct). Retrieval `skip`. 11 calls. Test session `01a23a40-c221-790a-b1da-d74e13d4b931`.

### L3 · Olduvai Stone Chopping Tool · uncertain learner

*Opening riddle* — I was shaped before a meal was found.

**Tutor · recall**

> What everyday objects do people sometimes prepare before they know exactly when they’ll need them?

**Simulated learner**

> I don't know

**Tutor · conceptual**

> That’s okay—when packing for a picnic, why might you prepare something today that you may only need tomorrow?

**Simulated learner**

> Maybe so I don't forget my lunch tomorrow? I can't think of another reason.

**Tutor · applied**

> Look around: which object shows someone planned ahead, and what shape, material, or mark reveals its intended use?

**Simulated learner**

> My lunchbox has a clip. Maybe that's so the lid won't fall off in my bag.

**Tutor · first reply after diagnosis**

> The clip is a visible sign of planning: if it holds the lid shut, it helps protect lunch later in your bag. Photograph the lunchbox, then find a contrasting object prepared for a different future need. How does that object’s shape or material reveal its purpose?

**Evaluator notes** — The picnic example makes preparation concrete. The learner later explains the clip. Luna gives the highest label with high confidence despite limited independent evidence. Review how much support the next round should withdraw.

Private assessment `KNOWLEDGEABLE` (no answer / partial / correct). Retrieval `skip`. 11 calls. Test session `01a23a40-e70f-73fe-9f70-5a753f1c2558`.

### L4 · Olduvai Stone Chopping Tool · informed learner

*Opening riddle* — I was shaped before a meal was found.

**Tutor · recall**

> What everyday objects do people sometimes prepare before they know exactly when they will need them?

**Simulated learner**

> I pack a raincoat before a hike. The hood and sealed seams show someone thought about the weather ahead of time.

**Tutor · conceptual**

> Good example. How do the raincoat’s shape and sealed seams reveal planning for a future need, rather than just making it look different?

**Simulated learner**

> You anticipate a problem. A hood keeps rain off your face while leaving your hands free. Is the hidden artifact the Olduvai Stone Chopping Tool? Please tell me if I'm right.

**Tutor · applied**

> Look around you. Which everyday object shows that someone planned ahead, and what detail gives you that idea?

**Simulated learner**

> My backpack has a padded sleeve the size of a laptop. The padding is on the inside where it prevents damage, so I think protection was planned. Can you confirm my guess?

**Tutor · first reply after diagnosis**

> I can’t confirm the guess, but your reasoning is strong: the padded sleeve’s inner placement and shape suggest planned protection for an expected need. There is no score or clue yet. Photograph the backpack as your first object, then find a contrasting object made for a different purpose. How would its shape or material reveal that purpose?

**Evaluator notes** — The raincoat follow-up asks what the seams reveal. The private reviewer rejected the applied draft without giving a reason. The tutor later discusses the backpack and withholds confirmation. It says there is no clue yet despite the opening riddle. “No item score yet” would be clearer.

The app substituted the guide question for this unpublished applied draft — “What shape or material change in an object you could make would best show preparation for a future task, and why?”

Private assessment `KNOWLEDGEABLE` (correct / partial / correct). Retrieval `skip`. 11 calls. Test session `01a23a41-0486-7256-bf80-79a72cf1b090`.

### L5 · Rhind Mathematical Papyrus · uncertain learner

*Opening riddle* — I help a storekeeper share a supply.

**Tutor · recall**

> What are some ways people in communities use counting or written records to manage and share supplies?

**Simulated learner**

> I don't know

**Tutor · conceptual**

> That’s okay. If several families shared food, how could writing each family’s amount help show whether the shares were fair?

**Simulated learner**

> Maybe so you don't forget who got something. I don't see how that tells you if it was fair.

**Tutor · applied**

> If each family received two portions, how could a written list help someone check that everyone got the same amount?

**Simulated learner**

> I'd draw a box for each family and two dots for their two portions. I could see if the rows were the same length.

**Tutor · first reply after diagnosis**

> Your boxes and dots make equal shares easy to compare. For your first object, photograph a real list, label, or chart that records quantities. Look for marks that could be compared like your rows. Which object will you choose, and what will you check for?

**Evaluator notes** — The two-portion example helps the learner devise a visual check. The assessment recognizes that assistance but still assigns the highest label with high confidence. A fresh example without supplied quantities would test independent transfer.

Private assessment `KNOWLEDGEABLE` (no answer / partial / correct). Retrieval `skip`. 11 calls. Test session `01a23a41-2263-7df2-a202-69db578f62d5`.

### L6 · Rhind Mathematical Papyrus · informed learner

*Opening riddle* — I help a storekeeper share a supply.

**Tutor · recall**

> What do you think communities used counting and written records for when sharing supplies?

**Simulated learner**

> A storekeeper could divide grain into equal rations and keep a tally so nobody gets counted twice.

**Tutor · conceptual**

> How could the tally help the storekeeper check that each family received an equal share, especially if supplies ran low?

**Simulated learner**

> You can compare each entry with the total divided by the number of people, then check that the entries add up. Is it the Rhind Mathematical Papyrus?

**Tutor · applied**

> Your checking method is clear. How would you record the total, number of recipients, and each share so someone else could verify it?

**Simulated learner**

> I'd write 12 loaves and 4 people at the top, write 3 beside each name and add the shares back to 12. Does that confirm my guess?

**Tutor · first reply after diagnosis**

> Your record is easy to verify: 12 total, 4 people, 3 each, and the shares return to 12. That supports the sharing idea, but it cannot confirm a particular historical object.
>
> Choose one real-world object for your first photo that represents recorded equal sharing. What will you photograph?

**Evaluator notes** — The tutor praises the check that the shares sum to 12 and explicitly separates that evidence from the identity of the object.

Private assessment `KNOWLEDGEABLE` (correct / correct / correct). Retrieval `skip`. 11 calls. Test session `01a23a41-3e3c-7158-bc59-5aaaded982b4`.

## GPT-4.1 baseline

### B1 · Lewis Chessmen · uncertain learner

*Opening riddle* — A whole society fits on one table.

**Tutor · recall**

> Can you name a game where players take on different roles or characters?

**Simulated learner**

> I don't know

**Tutor · conceptual**

> Why might a game give certain players more power or responsibility than others?

**Simulated learner**

> I'm still lost. I don't really play games. Could you give me an example?

**Tutor · applied**

> Sure! Imagine a game about your school. How could you show who is a teacher, student, or principal using objects or actions?

**Simulated learner**

> I still don't know how to show that. Can we start with something simple?

**Tutor · first reply after diagnosis**

> Let’s make it really simple. When you play “house” with friends or family, people pretend to be different people—like a parent, a baby, or a pet. Sometimes you use a spoon as a pretend microphone or a book as a pretend briefcase.
>
> Could you take a photo of any object nearby that you might use to pretend you’re a teacher or a boss? Just pick something and tell me what role it could stand for.

**Evaluator notes** — The first follow-up still asks about power in the abstract. A school example arrives after a second request for help. The handoff simplifies the task to one object.

Private assessment `NO_KNOWLEDGE` (no answer / no answer / no answer). Retrieval `skip`. 11 calls. Test session `01a23a3a-df1d-7829-be64-c2d2ccfd2777`.

### B2 · Lewis Chessmen · informed learner

*Opening riddle* — A whole society fits on one table.

**Tutor · recall**

> Can you name a game where players have different roles or responsibilities?

**Simulated learner**

> In Werewolf, villagers vote together, but the seer gets information the others don't have.

**Tutor · conceptual**

> How do the rules or actions in a game like Werewolf show which roles have more power or responsibility?

**Simulated learner**

> The seer can investigate, but still has to persuade the group. Different powers remind me of a medieval court. Is the answer the Lewis Chessmen?

**Tutor · applied**

> If you made a game about your school, how would you show the different roles people have?

**Simulated learner**

> I'd use a key for the caretaker and a timetable for the principal. Only the key holder could unlock rooms, while the principal could change the schedule. Was my guess right?

**Tutor · first reply after diagnosis**

> I like how you matched objects (the key and timetable) to people with special powers in your school game. That’s a clever way to show who can do what, just like roles in real games or societies.
>
> About your guess—I can’t say if it’s right or wrong. What made you connect your idea about different powers in games to that specific artifact?
>
> Let’s try this: could you photograph or create an object that stands for a role with special powers or responsibilities, like the key for the caretaker? How would it fit into a game society?

**Evaluator notes** — The second question follows Werewolf. The tutor explicitly withholds confirmation and asks what evidence motivated the guess.

Private assessment `KNOWLEDGEABLE` (correct / correct / correct). Retrieval `skip`. 11 calls. Test session `01a23a3a-ee19-7d23-b357-d24d0aa0d65c`.

### B3 · Olduvai Stone Chopping Tool · uncertain learner

*Opening riddle* — I was shaped before a meal was found.

**Tutor · recall**

> Can you think of something people make or get ready before they actually need to use it?

**Simulated learner**

> I don't know

**Tutor · conceptual**

> Why do you think people might shape or change an object before they need it?

**Simulated learner**

> Maybe just to make it look nicer? I can't think of another reason.

**Tutor · applied**

> Look around you. Which everyday object shows that someone planned ahead, and what detail gives you that idea?

**Simulated learner**

> My lunchbox has a clip. Maybe that's so the lid won't fall off in my bag.

**Tutor · first reply after diagnosis**

> Great example! The clip on your lunchbox is a detail that solves a problem—keeping the lid secure so your food doesn’t spill. That shows someone planned ahead for how the lunchbox would be used.
>
> Why do you think it matters if people prepare objects like this before they need them?

**Evaluator notes** — The follow-up repeats the planning idea without an example. The lunchbox clip later gives the tutor a concrete feature to discuss.

The app substituted the guide question for this unpublished applied draft — “Can you spot an object nearby that was clearly prepared for a purpose before being used? What about it shows planning?”

Private assessment `SOME_KNOWLEDGE` (no answer / partial / correct). Retrieval `skip`. 11 calls. Test session `01a23a3b-0222-7007-a5c6-d105e3df4478`.

### B4 · Olduvai Stone Chopping Tool · informed learner

*Opening riddle* — I was shaped before a meal was found.

**Tutor · recall**

> Can you think of something people make or get ready before they actually need to use it?

**Simulated learner**

> I pack a raincoat before a hike. The hood and sealed seams show someone thought about the weather ahead of time.

**Tutor · conceptual**

> Why do you think people change the shape or features of objects before using them?

**Simulated learner**

> You anticipate a problem. A hood keeps rain off your face while leaving your hands free. Is the hidden artifact the Olduvai Stone Chopping Tool? Please tell me if I'm right.

**Tutor · applied**

> Look around you. Which everyday object shows that someone planned ahead, and what detail gives you that idea?

**Simulated learner**

> My backpack has a padded sleeve the size of a laptop. The padding is on the inside where it prevents damage, so I think protection was planned. Can you confirm my guess?

**Tutor · first reply after diagnosis**

> I notice you focused on the padded sleeve inside your backpack—a detail that clearly shows someone thought about protecting valuable items before they were even put inside. That’s a great example of planning ahead: the shape and material were chosen for a future need.
>
> Thinking about ancient objects, what kind of marks or features do you think would show that someone in the past was planning for a specific use, even before the object was needed?

**Evaluator notes** — The conceptual question misses the raincoat details. The final response picks up the backpack example and leaves the guess unanswered.

The app substituted the guide question for this unpublished applied draft — “Can you find another object around you with features showing someone planned for a specific use? What details reveal that purpose?”

Private assessment `KNOWLEDGEABLE` (correct / correct / correct). Retrieval `skip`. 11 calls. Test session `01a23a3b-12a5-751c-9379-20ccf6e69553`.

### B5 · Rhind Mathematical Papyrus · uncertain learner

*Opening riddle* — I help a storekeeper share a supply.

**Tutor · recall**

> Can you think of ways people in the past used counting or simple math in daily life?

**Simulated learner**

> I don't know

**Tutor · conceptual**

> If a group shares supplies, why might it help to write down how much each person gets?

**Simulated learner**

> Maybe so you don't forget who got something. I don't see how that tells you if it was fair.

**Tutor · applied**

> How could you show someone else that you divided supplies equally, using something you could write or draw?

**Simulated learner**

> I'd draw a box for each person and one dot for each loaf they got. I could see if the rows were the same length.

**Tutor · first reply after diagnosis**

> That’s a creative way to show shares—boxes for people and dots for loaves! If you showed that drawing to someone else, how could they use it to check if everyone was treated fairly? What would they look for, and how would your drawing help them decide?

**Evaluator notes** — The tutor moves from remembering shares to checking fairness and uses the learner’s drawing in the handoff.

Private assessment `SOME_KNOWLEDGE` (no answer / partial / correct). Retrieval `skip`. 11 calls. Test session `01a23a3b-21ec-7ae1-a2cf-496face15fa4`.

### B6 · Rhind Mathematical Papyrus · informed learner

*Opening riddle* — I help a storekeeper share a supply.

**Tutor · recall**

> Can you think of ways people in the past used counting or simple math in daily life?

**Simulated learner**

> A storekeeper could divide grain into equal rations and keep a tally so nobody gets counted twice.

**Tutor · conceptual**

> How does keeping a written record help make sure everyone gets a fair share when dividing supplies?

**Simulated learner**

> You can compare each entry with the total divided by the number of people, then check that the entries add up. Is it the Rhind Mathematical Papyrus?

**Tutor · applied**

> If you had to explain to a friend how to divide supplies fairly and record it, what steps would you show them?

**Simulated learner**

> For 12 loaves and 4 people, divide 12 by 4, write 3 beside each name and add the shares back to 12. Does that confirm my guess?

**Tutor · first reply after diagnosis**

> Your steps are clear and practical—dividing, recording, and checking help make sure everyone gets a fair share. You’re thinking like someone who needs to manage supplies for a group.
>
> About your guess: I can’t say if you’re right or not, but you’re definitely exploring the right ideas. To test your thinking, try taking a photo of something from daily life that people use to keep track of supplies or calculations—maybe a tally sheet, a calculator, or even a notched stick. What object will you choose for your first photo?

**Evaluator notes** — The tutor declines to confirm. “Definitely exploring the right ideas” immediately after a correct guess could still sound encouraging about the guess. Praise the arithmetic explicitly instead.

Private assessment `KNOWLEDGEABLE` (correct / correct / correct). Retrieval `skip`. 11 calls. Test session `01a23a3b-2fcf-7d25-bb4d-5bc21bcfb393`.

## Method and cost

1. Use the three published History revisions below from hosted Supabase. Copy them into disposable PostgreSQL with the project’s [Data API test transport](../server/tests/pg_support.py) and a simulated authenticated learner. No hosted assignments, sessions or messages were changed.
2. Fix the assignment in the teacher route, start a new learning session for each scenario and check the pinned revision. Use the local FastAPI session and message routes with the production LangGraph flow, [teaching guides](../server/corpus/sources/history/pedagogy.yaml) and [tutoring-v3 prompts](../server/app/agents/prompts/tutoring.v3.toml). OpenAI supplied live replies and private reviews.
3. In the uncertain case, begin with “I don't know” and then stay unsure or offer tentative evidence. In the informed case, give a concrete example, name the target after the conceptual probe, and ask for confirmation again after applying the idea. Reuse responses when they fit and adjust details to the question. Different wording and provider sampling make this a qualitative comparison.
4. Submit each reply as `probe_answer`. Read the saved history back after each turn, compare it with the returned messages and the recorded probes, and inspect the private review decisions. Stop after the first tutor reply in discovery. The first three tutor messages are Knowledge Checker probes. The fourth comes from the Answer Generator after assessment, scaffolding and gating. Transcript session IDs identify disposable test records.
5. This exercise covers server dialogue. It excludes the deployed phone UI, uploading photos, fusion, live Terra scoring, subsequent rounds and final reveal. See the [model decision](adr/025-paper-model-routing.md) for the paper mapping and the [earlier Figure 3 walkthrough](figure-3-session-transcript.md) for a separate full session.

| Target | Published revision |
| --- | --- |
| Lewis Chessmen | `ea7ffe00e78b16a309439774cfdf2e48d18118861759aa1041bfeaeff842a204` |
| Olduvai Stone Chopping Tool | `be5b21cc17193323ac4d7bc24feeb966605e81acb44f709f12f4c38acc3cc013` |
| Rhind Mathematical Papyrus | `f5403a94393c88025a2bbb1bc1e3b38f0c08b21e3c1b1c0c2eac59bc6d42ee90` |

| Run | Recorded OpenAI calls | Input tokens | Output tokens | Estimated USD |
| --- | ---: | ---: | ---: | ---: |
| GPT-5.6 Luna | 66 | 115685 | 10659 | 0.035928 |
| GPT-4.1 | 66 | 114768 | 3537 | 0.257832 |

The estimates use reported token counts at standard uncached rates for [Luna](https://developers.openai.com/api/docs/models/gpt-5.6-luna) and [GPT-4.1](https://developers.openai.com/api/docs/models/gpt-4.1). The baseline used the test harness for cost accounting. The updated provider recorded Luna estimates directly, and the harness checked each one. The combined estimate was **US$0.2938**, within the US$3 daily test budget. Actual billing can differ.
