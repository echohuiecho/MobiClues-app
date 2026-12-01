from pathlib import Path

from pydantic import BaseModel

from app.agents.read import read_once
from app.agents.schemas import FusionConcept, ItemDescription
from app.providers.base import LLM, LLMResult, TextPart

_PROMPT = Path(__file__).parent / "prompts" / "alchemist.v1.md"
_SUFFIX = (
    "single object, centred, studio lighting, plain background, "
    "illustrated museum-catalogue style, no people, no text"
)


async def fuse_concept(
    llm: LLM,
    left: ItemDescription,
    right: ItemDescription,
    *,
    temperature: float,
    timeout_s: float,
) -> LLMResult[BaseModel]:
    async def _ask() -> LLMResult[BaseModel]:
        return await llm.generate_json(
            system=_PROMPT.read_text(encoding="utf-8"),
            parts=[
                TextPart(text=left.model_dump_json()),
                TextPart(text=right.model_dump_json()),
            ],
            schema=FusionConcept,
            temperature=temperature,
            seed=1,
            timeout_s=timeout_s,
        )

    result = await read_once(_ask, "Item fusion could not be completed")
    concept = result.value
    if isinstance(concept, FusionConcept) and _SUFFIX not in concept.image_prompt:
        concept.image_prompt = f"{concept.image_prompt}. {_SUFFIX}"
    return result
