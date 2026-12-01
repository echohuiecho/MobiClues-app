"""Progression rules for a successful action in the three-round learning workflow."""

from dataclasses import dataclass, replace
from typing import Literal

KnowledgeLevel = Literal["NO_KNOWLEDGE", "SOME_KNOWLEDGE", "KNOWLEDGEABLE"]
Phase = Literal["opening_probes", "discovery", "final_submission", "revealed"]


@dataclass(frozen=True)
class LearningProgress:
    round_no: int = 1
    phase: Phase = "opening_probes"
    level: KnowledgeLevel | None = None
    photos: int = 0
    fusions: int = 0
    questions: int = 0
    debriefed: bool = False

    def _require_phase(self, phase: Phase) -> None:
        if self.phase != phase:
            raise ValueError(f"Action requires {phase}")

    def diagnose(self, answered_probes: int, level: KnowledgeLevel) -> "LearningProgress":
        self._require_phase("opening_probes")
        if answered_probes not in (2, 3):
            raise ValueError("Answer two or three opening probes")
        return replace(self, phase="discovery", level=level)

    def capture(self) -> "LearningProgress":
        self._require_phase("discovery")
        if self.photos >= 5:
            raise ValueError("Photo allowance used")
        return replace(self, photos=self.photos + 1, debriefed=False)

    def fuse(self) -> "LearningProgress":
        self._require_phase("discovery")
        if self.fusions:
            raise ValueError("Fusion allowance used")
        return replace(self, fusions=1, debriefed=False)

    def ask_question(self) -> "LearningProgress":
        self._require_phase("discovery")
        if self.questions >= 3:
            raise ValueError("Question allowance used")
        return replace(self, questions=self.questions + 1)

    def debrief(self) -> "LearningProgress":
        self._require_phase("discovery")
        if not (self.photos or self.fusions):
            raise ValueError("Discover an item before debriefing")
        return replace(self, debriefed=True)

    def close_round(self, level: KnowledgeLevel) -> "LearningProgress":
        """Apply the Knowledge Checker's completed re-assessment at the round boundary."""
        self._require_phase("discovery")
        if self.round_no == 1 and self.photos < 3:
            raise ValueError("Round one needs three photos")
        if self.round_no == 2 and not self.fusions:
            raise ValueError("Round two needs a fusion")
        if not self.debriefed:
            raise ValueError("Debrief the latest clue")
        if self.round_no == 3:
            return replace(self, phase="final_submission", level=level)
        return LearningProgress(round_no=self.round_no + 1, phase="discovery", level=level)

    def submit(self) -> "LearningProgress":
        """Apply an accepted final item submission after the caller validates ownership."""
        self._require_phase("final_submission")
        return replace(self, phase="revealed")
