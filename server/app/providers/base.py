from dataclasses import dataclass
from typing import Protocol

from pydantic import BaseModel


class PlainTextReply(BaseModel):
    """A plain-text model response carried through the same audited provider interface."""

    text: str


class TextPart(BaseModel):
    text: str


class ImagePart(BaseModel):
    data: bytes
    media_type: str = "image/jpeg"


@dataclass
class LLMResult[T]:
    value: T
    model_id: str
    latency_ms: int
    input_tokens: int
    output_tokens: int
    est_cost_usd: float


@dataclass
class ImageResult:
    data: bytes
    model_id: str
    latency_ms: int
    est_cost_usd: float


class LLM(Protocol):
    async def generate_json(
        self,
        *,
        system: str,
        parts: list[TextPart | ImagePart],
        schema: type[BaseModel],
        temperature: float,
        seed: int | None,
        timeout_s: float,
    ) -> LLMResult[BaseModel]: ...


class ImageGen(Protocol):
    async def render(
        self,
        *,
        prompt: str,
        size: str = "1024x1024",
        timeout_s: float,
    ) -> ImageResult: ...
