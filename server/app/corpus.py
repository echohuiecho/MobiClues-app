from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

from app.config import SERVER_ROOT


class BilingualName(BaseModel):
    en: str
    zh_hant: str


class Citation(BaseModel):
    title: str
    url: str
    accessed: str


class Calibration(BaseModel):
    item: str
    expected: dict[str, float]


class RevealDoc(BaseModel):
    summary: str
    image: str
    licence: str

    @field_validator("summary")
    @classmethod
    def summary_length(cls, value: str) -> str:
        words = len(value.split())
        if words < 60 or words > 100:
            raise ValueError(f"reveal summary must be 60 to 100 words, got {words}")
        return value


class CorpusArtifact(BaseModel):
    id: str
    name: BilingualName
    aliases: list[str] = Field(min_length=1)
    theme: str
    difficulty: Literal["easy", "hard"] = "hard"
    profile: dict[str, list[str]]
    clue_ladder: list[str] = Field(min_length=5, max_length=5)
    calibration: list[Calibration] = Field(min_length=3)
    probe_hints: list[str]
    reveal: RevealDoc
    sources: list[Citation] = Field(min_length=1)

    @model_validator(mode="after")
    def clues_do_not_name_the_artifact(self) -> CorpusArtifact:
        leaked = [clue for clue in self.clue_ladder if clue_leaks(clue, self)]
        if leaked:
            raise ValueError(f"{self.id} clue names the artifact: {leaked[0]}")
        return self


def folded(text: str) -> str:
    return "".join(text.casefold().split())


def clue_leaks(clue: str, artifact: CorpusArtifact) -> bool:
    haystack = folded(clue)
    needles = [artifact.name.en, artifact.name.zh_hant, *artifact.aliases]
    return any(folded(needle) and folded(needle) in haystack for needle in needles)


def load_artifact(path: Path) -> CorpusArtifact:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return CorpusArtifact.model_validate(raw)


def load_corpus(root: Path | None = None) -> list[CorpusArtifact]:
    directory = (root or SERVER_ROOT) / "corpus" / "artifacts"
    paths = sorted(directory.glob("*.yaml"))
    if not paths:
        raise ValueError(f"no artifacts in {directory}")
    return [load_artifact(path) for path in paths]
