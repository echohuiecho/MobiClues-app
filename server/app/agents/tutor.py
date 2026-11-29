from pathlib import Path

from pydantic import BaseModel

from app.agents.read import read_once
from app.agents.schemas import ScoreCard, TutorReply
from app.providers.base import LLM, LLMResult, TextPart

_PROMPT = Path(__file__).parent / "prompts" / "tutor.v1.md"


def focus_dimension(card: ScoreCard) -> str:
    scores = {
        "conceptual": card.conceptual.score,
        "cultural": card.cultural.score,
        "visual": card.visual.score,
    }
    return min(scores, key=lambda name: scores[name])


def _shorten(text: str) -> str:
    words = text.split()
    if len(words) <= 60:
        return text.strip()
    return " ".join(words[:60])


async def write_clue(
    llm: LLM,
    *,
    ladder: list[str],
    level: int,
    card: ScoreCard,
    ask_question: bool,
    timeout_s: float,
) -> LLMResult[BaseModel]:
    dimension = focus_dimension(card)
    prepared = ladder[max(0, min(len(ladder), level) - 1)]

    async def _ask() -> LLMResult[BaseModel]:
        return await llm.generate_json(
            system=_PROMPT.read_text(encoding="utf-8"),
            parts=[
                TextPart(
                    text=(
                        f"LEVEL {level}\nDIMENSION {dimension}\nCLUE {prepared}\n"
                        f"ASK_QUESTION {ask_question}"
                    )
                )
            ],
            schema=TutorReply,
            temperature=0.4,
            seed=level,
            timeout_s=timeout_s,
        )

    result = await read_once(_ask, "The tutor could not answer")
    reply = result.value
    if isinstance(reply, TutorReply):
        reply.text = _shorten(reply.text) or prepared
        reply.dimension = dimension  # type: ignore[assignment]
        reply.level = level
        if ask_question and not reply.question:
            reply.question = "What else could share this use?"
    return result
