from pathlib import Path

from pydantic import BaseModel

from app.agents.read import read_once
from app.agents.schemas import ArtifactDraft
from app.api.errors import APIError
from app.providers.base import LLM, LLMResult, TextPart

_PROMPT = Path(__file__).parent / "prompts" / "author.v2.md"


async def draft_artifact(
    llm: LLM,
    *,
    criteria: str,
    theme: str | None,
    temperature: float,
    timeout_s: float,
) -> LLMResult[ArtifactDraft]:
    lines = [criteria.strip()]
    if theme:
        lines.insert(0, f"Theme: {theme}")

    async def _ask() -> LLMResult[BaseModel]:
        return await llm.generate_json(
            system=_PROMPT.read_text(encoding="utf-8"),
            parts=[TextPart(text="\n".join(lines))],
            schema=ArtifactDraft,
            temperature=temperature,
            seed=1,
            timeout_s=timeout_s,
        )

    result = await read_once(_ask, "The author could not draft an artifact")
    draft = result.value
    if not isinstance(draft, ArtifactDraft):
        raise APIError(502, "AI_UNAVAILABLE", "The author could not draft an artifact")
    return LLMResult(
        value=draft,
        model_id=result.model_id,
        latency_ms=result.latency_ms,
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
        est_cost_usd=result.est_cost_usd,
    )
