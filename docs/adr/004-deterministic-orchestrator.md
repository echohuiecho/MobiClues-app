# ADR-004: A deterministic orchestrator

The agents do not call each other. `app/core/orchestrator.py` is ordinary Python. It runs the guardian, the curator or the alchemist, the assessor, and the tutor in a fixed order, and it passes typed Pydantic objects between them.

Only the assessor, the tutor, and the referee see the hidden artifact. A schema failure gets one repair attempt. A clue that names the artifact is rewritten once and then replaced by the pre-written ladder line. That order is what the tests and the fault injection exercise.
