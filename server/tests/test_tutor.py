import pytest
from app.agents.schemas import DimensionScore, ScoreCard
from app.agents.tutor import focus_dimension, write_clue
from app.providers.mock import MockLLM


def _card(visual: float) -> ScoreCard:
    return ScoreCard(
        conceptual=DimensionScore(evidence=["use"], score=8),
        cultural=DimensionScore(evidence=["place"], score=8),
        visual=DimensionScore(evidence=["form"], score=visual),
    )


def test_the_clue_aims_at_the_weakest_dimension() -> None:
    assert focus_dimension(_card(2)) == "visual"


@pytest.mark.asyncio
async def test_the_reply_stays_short() -> None:
    result = await write_clue(
        MockLLM(),
        ladder=["I belong to a weekend ritual.", "We stack."],
        level=1,
        card=_card(2),
        ask_question=False,
        timeout_s=30,
    )
    from app.agents.schemas import TutorReply

    assert isinstance(result.value, TutorReply)
    assert len(result.value.text.split()) <= 60
    assert result.value.dimension == "visual"
