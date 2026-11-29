import pytest
from app.agents.schemas import ItemDescription, ScoreCard
from app.providers.base import ImagePart, TextPart
from app.providers.mock import MockImageGen, MockLLM


@pytest.mark.asyncio
async def test_the_same_image_always_describes_the_same_object() -> None:
    provider = MockLLM()
    parts = [ImagePart(data=b"mug-bytes")]
    first = await provider.generate_json(
        system="describe",
        parts=parts,
        schema=ItemDescription,
        temperature=0.2,
        seed=1,
        timeout_s=30,
    )
    second = await provider.generate_json(
        system="describe",
        parts=parts,
        schema=ItemDescription,
        temperature=0.2,
        seed=1,
        timeout_s=30,
    )
    assert isinstance(first.value, ItemDescription)
    assert first.value.title == second.value.title
    assert first.est_cost_usd == 0


@pytest.mark.asyncio
async def test_scores_stay_inside_the_rubric() -> None:
    provider = MockLLM()
    result = await provider.generate_json(
        system="woven basket steam",
        parts=[TextPart(text="a woven basket used to steam food")],
        schema=ScoreCard,
        temperature=0,
        seed=None,
        timeout_s=30,
    )
    card = result.value
    assert isinstance(card, ScoreCard)
    for dimension in (card.conceptual, card.cultural, card.visual):
        assert 0 <= dimension.score <= 10
        assert dimension.evidence


@pytest.mark.asyncio
async def test_rendered_card_is_a_jpeg() -> None:
    image = await MockImageGen().render(prompt="museum object", timeout_s=60)
    assert image.data[:2] == b"\xff\xd8"
    assert image.model_id == "mock-image"
