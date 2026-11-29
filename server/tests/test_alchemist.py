import pytest
from app.agents.alchemist import fuse_concept
from app.agents.schemas import FusionConcept, ItemDescription
from app.providers.mock import MockLLM

_TEXT = (
    "A plain everyday object with a matte surface and a simple handle, "
    "photographed on a table in ordinary daylight with no writing on it."
)


def _item(title: str) -> ItemDescription:
    return ItemDescription(
        subject_type="object",
        contains_person=False,
        unsafe=False,
        title=title,
        materials=["ceramic"],
        markings=[],
        visible_text=[],
        visual_features=["handheld"],
        likely_function="household use",
        description=_TEXT,
    )


@pytest.mark.asyncio
async def test_the_image_prompt_keeps_the_house_style() -> None:
    result = await fuse_concept(
        MockLLM(),
        _item("Mug"),
        _item("Basket"),
        temperature=0.8,
        timeout_s=30,
    )
    assert isinstance(result.value, FusionConcept)
    assert "no people, no text" in result.value.image_prompt
