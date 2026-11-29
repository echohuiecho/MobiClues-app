from pathlib import Path

from pydantic import BaseModel, ValidationError

from app.agents.read import reply_detail
from app.agents.schemas import ItemDescription
from app.api.errors import APIError
from app.providers.base import LLM, ImagePart, LLMResult, TextPart
from app.providers.mlx_local import UnreadableReply

_PROMPT = Path(__file__).parent / "prompts" / "curator.v1.md"
_REPAIR = (
    "Reply with ItemDescription JSON only. "
    "Set markings and visible_text to empty arrays. "
    "Do not list every mark. "
    "components is at most four short objects, or empty. "
    "contains_person and unsafe are still required."
)


def prompt_text() -> str:
    return _PROMPT.read_text(encoding="utf-8")


async def describe_image(
    llm: LLM,
    image: bytes,
    *,
    temperature: float,
    timeout_s: float,
) -> LLMResult[BaseModel]:
    system = prompt_text()
    parts: list[TextPart | ImagePart] = [
        TextPart(text="Describe this object."),
        ImagePart(data=image),
    ]
    try:
        return await llm.generate_json(
            system=system,
            parts=parts,
            schema=ItemDescription,
            temperature=temperature,
            seed=1,
            timeout_s=timeout_s,
        )
    except (ValidationError, UnreadableReply):
        repair = parts + [TextPart(text=_REPAIR)]
        try:
            return await llm.generate_json(
                system=system,
                parts=repair,
                schema=ItemDescription,
                temperature=0,
                seed=1,
                timeout_s=timeout_s,
            )
        except (ValidationError, UnreadableReply) as exc:
            raise APIError(
                502,
                "AI_UNAVAILABLE",
                reply_detail("The describer could not answer", exc),
            ) from exc
