from typing import Annotated, Literal

from pydantic import BaseModel, Field


class Attributes(BaseModel):
    function: str
    material: str
    appearance: str
    context: str


class Creation(BaseModel):
    title: str = Field(max_length=80)
    description: str
    attributes: Attributes


class PhotoCreation(Creation):
    valid: bool
    reason: str | None


class Lineage(BaseModel):
    from_a: str
    from_b: str
    integrating_idea: str


class FusedCreation(Creation):
    lineage: Lineage
    image_prompt: str


class FacetEvidence(BaseModel):
    matched: list[str]
    partial: list[str]
    missing: list[str]


class Evidence(BaseModel):
    conceptual: FacetEvidence
    cultural: FacetEvidence
    visual: FacetEvidence


FacetScore = Annotated[int, Field(ge=0, le=10, strict=True)]


class Facets(BaseModel):
    conceptual: FacetScore
    cultural: FacetScore
    visual: FacetScore


class Relevance(BaseModel):
    evidence: Evidence
    reasoning: str
    scores: Facets
    confidence: Literal["low", "medium", "high"]
    flags: list[Literal["injection", "mismatch", "unclear_image", "person", "inappropriate"]]
