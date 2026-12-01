# MobiClues architecture glossary

The source is *MobiClues: Constructivist Learning through Gamified Discovery and Multi-Agent AI Tutoring*, Section IV, “System Architecture: An Integrated Learning Session,” and the three-round prototype walkthrough.

## The learning session

| Term | Meaning |
| --- | --- |
| Learner | The person investigating the riddle. |
| Track | The subject of a learning session, such as History. |
| Learning session | The investigation of one hidden artifact, from the opening riddle through final item submission, reveal and closing reflection. |
| Round | One cycle of tutoring exchange, discovery action, and debrief and re-diagnosis. A session contains three rounds. |
| Turn | A single exchange or action within a round. A learner can create several items within the same round. |
| Riddle | The opening prompt about the hidden artifact. |
| Incremental clue | Feedback about how closely a creation matches the hidden artifact. Comparing clues helps the learner revise a hypothesis. |

## Discovery engine and tutoring engine

The **discovery engine** supports **item creation** from a camera photo and **item fusion** from two inventory items. Both produce a described item. Fusion also generates an image. **Relevance scoring** compares the item to the hidden artifact on conceptual, cultural and visual dimensions. The weighted score maps to an item tier of N, R, SR, SSR or UR. The mobile app presents this feedback through **clue display**.

The **tutoring engine** supports **multimodal chat**. A learner can attach an inventory item and discuss how its image, description or score bears on the riddle.

| Tutoring role | Responsibility |
| --- | --- |
| Knowledge Checker | Opens with probing questions and reassesses prior knowledge using dialogue and discoveries across rounds. |
| Scaffolding Agent | Chooses hints, language and depth for the learner’s assessed knowledge. |
| Gating Agent | Decides whether the turn calls for retrieval from the curated knowledge base. |
| Query Refiner | Formulates the search query when fresh retrieval is needed. |
| Retriever | Selects relevant passages from the vector index. |
| Answer Generator | Composes the tutor’s reply using scaffolding directives, dialogue, attached items and available evidence. |
| Peer Collaboration Agent | Provides opt-in simulated peer voices for discussion. |
| Reflection Agent | Prompts self-explanation and supplies the closing reflection at reveal. |

## Shared state

| Term | Contents |
| --- | --- |
| Curated knowledge base | Source passages for the track, searchable through a vector index. |
| Dialogue memory | Session history and prior exchanges available to the tutor. |
| Inventory | The learner’s created and fused items, including fusion parents and relevance scores. |
| Learner state | The learner model records a knowledge label, its rationale and evidence of misconceptions. The knowledge labels are `NO_KNOWLEDGE`, `SOME_KNOWLEDGE` and `KNOWLEDGEABLE`. |
