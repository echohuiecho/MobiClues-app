# MobiClues

MobiClues connects discovery and tutoring in a three-round learning session. A learner starts with a riddle, photographs objects to create inventory items, fuses pairs of items, and discusses the resulting clues in multimodal chat. After the final item submission, the app reveals the hidden artifact and invites a closing reflection.

The [architecture glossary](CONTEXT.md) follows Section IV of the MobiClues paper. The [implementation plan](docs/mobiclues-implementation-plan.md) describes the mobile and server components, and the [demo script](docs/demo-script.md) walks through a session.

Some published identifiers predate the paper. The HTTP field `theme` carries a learning track, the Supabase Auth claim `player` identifies a learner account, and older message records use `curator`, `alchemist` and `assessor` for item creation, item fusion and relevance scoring. The app translates these identifiers when it displays them.

