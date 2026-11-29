import pytest
from app.agents.assessor import counted_card, samples_for, score_once, summarise
from app.agents.schemas import (
    ComponentScore,
    DimensionScore,
    ImageAssessment,
    ItemDescription,
    ScoreCard,
)
from app.providers.mock import MockLLM

_ITEM = ItemDescription(
    subject_type="object",
    contains_person=False,
    unsafe=False,
    title="Woven Basket",
    materials=["bamboo"],
    markings=[],
    visible_text=[],
    visual_features=["round", "lidded"],
    likely_function="holding food over steam",
    description=(
        "A round lidded basket woven from split cane, light enough to stack, "
        "with a pale tan colour and no writing anywhere on the rim."
    ),
)


def test_a_local_assessor_scores_once() -> None:
    assert samples_for("mlx", 3) == 1
    assert samples_for("mock", 3) == 3
    assert samples_for("gemini", 3) == 3


@pytest.mark.asyncio
async def test_one_score_card_becomes_an_aggregate() -> None:
    result = await score_once(
        MockLLM(),
        item=_ITEM,
        profile="steam stacked basket",
        image=b"basket",
        temperature=0,
        seed=1,
        timeout_s=30,
    )
    assessment = result.value
    assert isinstance(assessment, ImageAssessment)
    assert assessment.components == []
    card, index = counted_card(assessment)
    assert index == -1
    aggregate, tier = summarise(card)
    assert 0 <= aggregate <= 10
    assert tier in {"N", "R", "SR", "SSR", "UR"}


class _Varying:
    def __init__(self) -> None:
        self.calls = 0

    async def generate_json(self, **_kwargs: object) -> object:
        from app.providers.base import LLMResult

        self.calls += 1
        score = [1.0, 9.0, 2.0, 3.0, 4.0][self.calls - 1]
        card = ImageAssessment(
            overall=ScoreCard(
                conceptual=DimensionScore(evidence=["use"], score=score),
                cultural=DimensionScore(evidence=["place"], score=4),
                visual=DimensionScore(evidence=["form"], score=4),
            ),
            components=[],
        )
        return LLMResult(card, "mock-text", 1, 1, 1, 0)


@pytest.mark.asyncio
async def test_a_wide_spread_takes_five_samples() -> None:
    from app.agents.assessor import score_stable

    llm = _Varying()
    merged, cards = await score_stable(
        llm,
        item=_ITEM,
        profile="profile",
        image=None,
        temperature=0,
        timeout_s=30,
        samples=3,
        extra_samples=2,
        spread_limit=2,
    )
    assert llm.calls == 5
    assert len(cards) == 5
    assert merged.overall.conceptual.score == 3.0


def _card(conceptual: float) -> ScoreCard:
    return ScoreCard(
        conceptual=DimensionScore(evidence=["use"], score=conceptual),
        cultural=DimensionScore(evidence=["place"], score=4),
        visual=DimensionScore(evidence=["form"], score=4),
    )


def _part(title: str, conceptual: float) -> ComponentScore:
    card = _card(conceptual)
    return ComponentScore(
        title=title,
        conceptual=card.conceptual,
        cultural=card.cultural,
        visual=card.visual,
    )


def test_a_closer_part_outranks_the_scene() -> None:
    assessment = ImageAssessment(
        overall=_card(2),
        components=[_part("Mahjong tiles", 9), _part("Green table", 1)],
    )
    card, index = counted_card(assessment)
    assert index == 0
    assert card.conceptual.score == 9


def test_a_tie_stays_with_the_overall_card() -> None:
    assessment = ImageAssessment(overall=_card(5), components=[_part("Tiles", 5)])
    card, index = counted_card(assessment)
    assert index == -1
    assert card.conceptual.score == 5


def test_the_counted_part_is_marked_in_the_evidence() -> None:
    from app.agents.assessor import evidence_for
    from app.api.schemas import score_parts_from

    assessment = ImageAssessment(overall=_card(2), components=[_part("Mahjong tiles", 9)])
    _winner, index = counted_card(assessment)
    parts = score_parts_from(evidence_for(assessment, index))
    assert [(part.label, part.counted) for part in parts] == [
        ("overall", False),
        ("Mahjong tiles", True),
    ]
    assert parts[1].score.aggregate > parts[0].score.aggregate


def test_a_named_part_keeps_the_model_score() -> None:
    assessment = ImageAssessment(
        overall=_card(4),
        components=[_part("Mahjong Tiles", 6), _part("Green Felt Surface", 2)],
    )
    card, index = counted_card(assessment)
    assert index == 0
    assert card.conceptual.score == 6
    assert card.cultural.score == 4
    assert card.visual.score == 4


def test_a_score_over_six_wins_only_for_the_named_artifact() -> None:
    from app.core.identity_score import capture_wins, tier_for_capture

    assert capture_wins(
        6.1,
        threshold=6.0,
        certain=9.0,
        title="Mahjong Tiles",
        name="Mahjong tiles",
        aliases=["麻雀牌", "game tiles"],
    )
    assert not capture_wins(
        6.1,
        threshold=6.0,
        certain=9.0,
        title="Green Felt Table",
        name="Mahjong tiles",
        aliases=["麻雀牌"],
    )
    assert not capture_wins(
        6.0,
        threshold=6.0,
        certain=9.0,
        title="Mahjong Tiles",
        name="Mahjong tiles",
        aliases=["麻雀牌"],
    )
    assert capture_wins(
        10.0,
        threshold=6.0,
        certain=9.0,
        title="Green Felt Table",
        name="Mahjong tiles",
        aliases=["麻雀牌"],
    )
    assert not capture_wins(
        9.0,
        threshold=6.0,
        certain=9.0,
        title="Green Felt Table",
        name="Mahjong tiles",
        aliases=["麻雀牌"],
    )
    assert capture_wins(
        7.1,
        threshold=6.0,
        certain=9.0,
        title="bamboo dim sum steamer basket",
        name="Bamboo dim sum steamer",
        aliases=["蒸籠", "dim sum steamer"],
    )
    assert tier_for_capture("N", titles=["Teapot"], hidden_id="chopsticks", won=False) == "U"
    assert (
        tier_for_capture("N", titles=["Green Felt Table"], hidden_id="mahjong-tiles", won=False)
        == "N"
    )
    assert (
        tier_for_capture(
            "N",
            titles=["mahjong tiles on green table", "Mahjong tiles"],
            hidden_id="chopsticks",
            won=False,
        )
        == "U"
    )
    assert tier_for_capture("SR", titles=["Teapot"], hidden_id="chopsticks", won=True) == "SR"


def _lion_item() -> ItemDescription:
    return ItemDescription(
        subject_type="object",
        contains_person=False,
        unsafe=False,
        title="Festival Stall Display",
        materials=["cloth", "paper"],
        markings=[],
        visible_text=[],
        visual_features=["bulging eyes", "fur trim", "pom-poms"],
        likely_function="decoration for a celebration",
        description=(
            "A stall display with a painted lion head on a shelf. The head has bulging eyes, "
            "white fur trim, pom-poms and small mirrors, next to a folded red cloth."
        ),
        components=[
            {"title": "Lion head", "description": "a painted head with a hinged jaw"},
            {"title": "Wooden shelf", "description": "a plain shelf"},
        ],
    )


def _lion_target():  # type: ignore[no-untyped-def]
    from app.agents.assessor import target_for

    return target_for(
        "Lion dance head",
        "醒獅頭",
        ["southern lion head", "festival beast head"],
        {
            "conceptual": ["a large head worn by the front dancer of a two-person beast"],
            "cultural": ["Lunar New Year and temple festivals"],
            "visual": ["a hinged jaw with a movable tongue", "bright fur, mirrors, and pom-poms"],
            "materials": ["bamboo strips", "tissue paper", "cloth"],
            "calibration": [{"item": "x", "expected": {}}],
        },
    )


def test_a_lion_head_part_at_3_8_is_lifted_and_counted() -> None:
    from app.agents.assessor import apply_similarity
    from app.config import SimilarityConfig

    flat = DimensionScore(evidence=["form"], score=3.8)
    assessment = ImageAssessment(
        overall=_card(3),
        components=[
            ComponentScore(title="Lion head", conceptual=flat, cultural=flat, visual=flat),
            _part("Wooden shelf", 1),
        ],
    )
    lifted, breakdown = apply_similarity(
        assessment, _lion_item(), _lion_target(), SimilarityConfig()
    )
    card, index = counted_card(lifted)
    aggregate, tier = summarise(card)
    assert index == 0
    assert aggregate >= 7.0
    assert tier in {"SSR", "UR"}
    shelf = summarise(_as_card(lifted.components[1]))[0]
    assert shelf < 7.0
    parts = breakdown["parts"]
    assert isinstance(parts, list) and parts[0]["label"] == "Lion head"
    assert "Lion dance head" not in str(breakdown)


def test_similarity_never_lowers_a_card() -> None:
    from app.agents.assessor import apply_similarity
    from app.config import SimilarityConfig

    assessment = ImageAssessment(overall=_card(9), components=[_part("Wooden shelf", 8)])
    lifted, _breakdown = apply_similarity(
        assessment, _lion_item(), _lion_target(), SimilarityConfig()
    )
    assert lifted.overall.conceptual.score >= 9
    assert lifted.components[0].conceptual.score >= 8


def test_a_dancing_lion_head_wins_between_the_lines() -> None:
    from app.core.identity_score import capture_wins

    assert capture_wins(
        7.4,
        threshold=7.0,
        certain=9.0,
        title="Dancing Lion Head",
        name="Lion dance head",
        aliases=["醒獅頭", "southern lion head"],
    )


def _as_card(component: ComponentScore) -> ScoreCard:
    return ScoreCard(
        conceptual=component.conceptual,
        cultural=component.cultural,
        visual=component.visual,
    )


def test_summarise_uses_the_weights() -> None:
    card = ScoreCard(
        conceptual=DimensionScore(evidence=["use"], score=7),
        cultural=DimensionScore(evidence=["place"], score=6.5),
        visual=DimensionScore(evidence=["form"], score=4),
    )
    assert summarise(card) == (6.1, "SR")
