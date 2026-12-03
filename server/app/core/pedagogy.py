"""Corpus-derived opening context and private disclosure rules for active sessions."""

import unicodedata
from dataclasses import dataclass
from functools import cache
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, Field, StringConstraints, field_validator

from app.api.errors import APIError
from app.config import SERVER_ROOT
from app.db.models import Artifact
from app.safety.photo_advice import private_photo_risk

ProbeLevel = Literal["recall", "conceptual", "applied"]
LEVELS: tuple[ProbeLevel, ...] = ("recall", "conceptual", "applied")
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=800)]


class Pedagogy(BaseModel):
    topic: Text
    objectives: Text
    concepts: Text
    context: Text
    restricted_facts: list[Text] = Field(max_length=80)
    recall: Text
    conceptual: Text
    applied: Text

    @field_validator("recall", "conceptual", "applied")
    @classmethod
    def short_question(cls, value: str) -> str:
        if not is_question(value):
            raise ValueError("Use one question of at most 25 words.")
        return value

    @field_validator("restricted_facts")
    @classmethod
    def valid_rules(cls, values: list[str]) -> list[str]:
        if any(not fold(term) for rule in values for term in rule.split("+")):
            raise ValueError("Each restricted fact needs a phrase on both sides of +.")
        return values

    def teaching_context(self) -> dict[str, str]:
        return {key: getattr(self, key) for key in ("topic", "objectives", "concepts", "context")}


def is_question(text: str) -> bool:
    return (
        len(text.split()) <= 25
        and len(text) <= 240
        and text.endswith(("?", "？"))
        and text.count("?") + text.count("？") == 1
    )


@cache
def history_guides() -> dict[str, Pedagogy]:
    path = SERVER_ROOT / "corpus/sources/history/pedagogy.yaml"
    return {
        key: Pedagogy.model_validate(value)
        for key, value in yaml.safe_load(path.read_text("utf-8")).items()
    }


def guide_for(artifact: Artifact) -> Pedagogy:
    if saved := artifact.reveal.get("pedagogy"):
        return Pedagogy.model_validate(saved)
    # Published revisions from before the teacher editor already have stable History IDs.
    if artifact.theme == "history" and artifact.id in history_guides():
        return history_guides()[artifact.id]
    riddle = next(iter(artifact.clue_ladder or []), "")
    return Pedagogy(
        topic=artifact.theme,
        objectives="Connect a familiar practice to evidence in the opening riddle.",
        concepts="Purpose, everyday experience, observable evidence",
        context=riddle or "Use a familiar object and explain how it meets a need.",
        restricted_facts=[],
        recall="What everyday activity does the riddle remind you of?",
        conceptual="Which detail in the riddle suggests why someone might do that?",
        applied="What object near you could illustrate an idea from the riddle, and why?",
    )


def fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if c.isalnum())


@dataclass
class DisclosureRules:
    names: list[str]
    facts: list[str]
    summaries: dict[str, str]

    @classmethod
    def for_track(cls, artifacts: list[Artifact]) -> "DisclosureRules":
        names = []
        facts = []
        for artifact in artifacts:
            names.extend([artifact.id, artifact.name_en, artifact.name_zh_hant, *artifact.aliases])
            facts.extend(guide_for(artifact).restricted_facts)
        summaries = {a.name_en: a.reveal.get("summary", "") for a in artifacts}
        return cls(list(dict.fromkeys(filter(None, names))), list(dict.fromkeys(facts)), summaries)

    def permits(self, text: str, previous: str = "") -> bool:
        if private_photo_risk(text):
            return False
        current = fold(text)
        if not current or any(
            label in current for label in ("noknowledge", "someknowledge", "knowledgeable")
        ):
            return False
        prior = fold(previous)
        combined = prior + current
        for name in self.names:
            term = fold(name)
            if term and (term in current or (term in combined and term not in prior)):
                return False
        for rule in self.facts:
            terms = [fold(part) for part in rule.split("+")]
            if any(term in current for term in terms) and all(term in combined for term in terms):
                return False
        return True

    def fallback(self, preferred: str, previous: str) -> str:
        for text in (preferred, "Which feature supports your idea?", "What would you try next?"):
            if self.permits(text, previous):
                return text
        raise APIError(502, "AI_UNAVAILABLE", "The tutor could not produce a safe reply")

    def validate_guide(self, guide: Pedagogy, riddle: str) -> None:
        fields = [
            riddle,
            *guide.teaching_context().values(),
            guide.recall,
            guide.conceptual,
            guide.applied,
        ]
        if not self.permits(" ".join(fields)):
            raise APIError(
                422,
                "VALIDATION_ERROR",
                "Remove identifying details from the riddle, teaching context or questions.",
            )
