from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.core.pedagogy import Pedagogy


class SceneComponent(BaseModel):
    title: str = Field(max_length=60)
    description: str = Field(max_length=200)

    @model_validator(mode="before")
    @classmethod
    def _shorten(cls, value: object) -> object:
        if not isinstance(value, dict):
            return value
        raw_title = value.get("title")
        if isinstance(raw_title, str) and raw_title.strip():
            title = raw_title.strip()[:60]
        else:
            title = "Part"
        raw_description = value.get("description")
        if isinstance(raw_description, str) and raw_description.strip():
            description = raw_description.strip()[:200]
        else:
            description = title
        return {"title": title, "description": description}


class ItemDescription(BaseModel):
    subject_type: Literal["object", "person", "animal", "scene", "document", "screen"]
    contains_person: bool
    unsafe: bool
    title: str = Field(max_length=60)
    materials: list[str]
    markings: list[str]
    visible_text: list[str]
    visual_features: list[str]
    likely_function: str
    description: str = Field(min_length=120, max_length=600)
    components: list[SceneComponent] = Field(default_factory=list, max_length=4)

    @model_validator(mode="before")
    @classmethod
    def _cap_components(cls, value: object) -> object:
        if not isinstance(value, dict) or "components" not in value:
            return value
        raw = value.get("components")
        data = dict(value)
        data["components"] = raw[:4] if isinstance(raw, list) else []
        return data


class DimensionScore(BaseModel):
    evidence: list[str]
    score: float = Field(ge=0, le=10)


class ScoreCard(BaseModel):
    conceptual: DimensionScore
    cultural: DimensionScore
    visual: DimensionScore


class ComponentScore(BaseModel):
    title: str = Field(max_length=60)
    conceptual: DimensionScore
    cultural: DimensionScore
    visual: DimensionScore

    @model_validator(mode="before")
    @classmethod
    def _shorten_title(cls, value: object) -> object:
        if not isinstance(value, dict):
            return value
        data = dict(value)
        raw = data.get("title")
        data["title"] = raw.strip()[:60] if isinstance(raw, str) and raw.strip() else "Part"
        return data


class ImageAssessment(BaseModel):
    overall: ScoreCard
    components: list[ComponentScore] = Field(default_factory=list, max_length=4)

    @model_validator(mode="before")
    @classmethod
    def _shape(cls, value: object) -> object:
        if not isinstance(value, dict):
            return value
        data = dict(value)
        raw = data.get("components", [])
        data["components"] = raw[:4] if isinstance(raw, list) else []
        names = ("conceptual", "cultural", "visual")
        if "overall" not in data and all(name in data for name in names):
            data["overall"] = {name: data[name] for name in names}
        return data


class TutorReply(BaseModel):
    text: str
    dimension: Literal["conceptual", "cultural", "visual"]
    question: str | None = None


class FusionConcept(BaseModel):
    title: str = Field(max_length=60)
    description: str = Field(min_length=120, max_length=600)
    materials: list[str]
    image_prompt: str
    rationale: str


class GuessVerdict(BaseModel):
    correct: bool
    method: Literal["alias", "fuzzy", "llm"]
    confidence: float = Field(ge=0, le=1)


class Offer(BaseModel):
    give_item: str
    want_item: str
    pitch: str


class DraftName(BaseModel):
    en: str = Field(min_length=1, max_length=80)
    zh_hant: str = Field(min_length=1, max_length=80)


class DraftCalibration(BaseModel):
    item: str = Field(min_length=1, max_length=80)
    expected: dict[str, float]


class ArtifactDraft(BaseModel):
    pedagogy: Pedagogy
    name: DraftName
    aliases: list[str] = Field(min_length=1, max_length=8)
    theme: str = Field(min_length=1, max_length=40)
    profile: dict[str, list[str]]
    opening_riddle: str = Field(min_length=1)
    calibration: list[DraftCalibration] = Field(min_length=3, max_length=6)
    probe_hints: list[str] = Field(min_length=1, max_length=6)
    summary: str
    image_prompt: str = Field(min_length=1, max_length=400)
