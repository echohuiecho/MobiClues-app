from pathlib import Path

from pydantic import BaseModel

from app.agents.read import read_once
from app.agents.schemas import (
    ComponentScore,
    DimensionScore,
    ImageAssessment,
    ItemDescription,
    ScoreCard,
)
from app.config import SimilarityConfig
from app.core.similarity import (
    ArtifactTarget,
    identity,
    lift,
    noisy_or,
    profile_similarity,
    squash,
)
from app.core.tiers import tier_for, weighted_aggregate
from app.providers.base import LLM, ImagePart, LLMResult, TextPart

_PROMPT = Path(__file__).parent / "prompts" / "assessor.v3.md"


def prompt_text() -> str:
    return _PROMPT.read_text(encoding="utf-8")


def samples_for(provider: str, configured: int) -> int:
    """One local sample. The configured count stays for cloud and mock scoring."""
    if provider == "mlx":
        return 1
    return configured


async def score_once(
    llm: LLM,
    *,
    item: ItemDescription,
    profile: str,
    image: bytes | None,
    temperature: float,
    seed: int | None,
    timeout_s: float,
) -> LLMResult[BaseModel]:
    parts: list[TextPart | ImagePart] = [
        TextPart(text=f"HIDDEN ARTIFACT PROFILE:\n{profile}\nITEM:\n{item.model_dump_json()}"),
    ]
    if image is not None:
        parts.append(ImagePart(data=image))

    async def _ask() -> LLMResult[BaseModel]:
        return await llm.generate_json(
            system=prompt_text(),
            parts=parts,
            schema=ImageAssessment,
            temperature=temperature,
            seed=seed,
            timeout_s=timeout_s,
        )

    return await read_once(_ask, "The assessor could not answer")


def _median(values: list[float]) -> float:
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2 == 1:
        return ordered[middle]
    return round((ordered[middle - 1] + ordered[middle]) / 2, 1)


def _spread(values: list[float]) -> float:
    return max(values) - min(values)


async def score_stable(
    llm: LLM,
    *,
    item: ItemDescription,
    profile: str,
    image: bytes | None,
    temperature: float,
    timeout_s: float,
    samples: int,
    extra_samples: int,
    spread_limit: float,
) -> tuple[ImageAssessment, list[ImageAssessment]]:
    cards: list[ImageAssessment] = []

    async def take(seed: int) -> None:
        result = await score_once(
            llm,
            item=item,
            profile=profile,
            image=image,
            temperature=temperature,
            seed=seed,
            timeout_s=timeout_s,
        )
        card = result.value
        if not isinstance(card, ImageAssessment):
            raise TypeError("assessor returned the wrong schema")
        cards.append(card)

    for seed in range(samples):
        await take(seed)
    wide = any(
        _spread([getattr(card.overall, name).score for card in cards]) > spread_limit
        for name in ("conceptual", "cultural", "visual")
    )
    if wide:
        for offset in range(extra_samples):
            await take(samples + offset)
    last = cards[-1]
    merged = ImageAssessment(
        overall=ScoreCard(
            conceptual=DimensionScore(
                evidence=last.overall.conceptual.evidence,
                score=_median([card.overall.conceptual.score for card in cards]),
            ),
            cultural=DimensionScore(
                evidence=last.overall.cultural.evidence,
                score=_median([card.overall.cultural.score for card in cards]),
            ),
            visual=DimensionScore(
                evidence=last.overall.visual.evidence,
                score=_median([card.overall.visual.score for card in cards]),
            ),
        ),
        components=last.components,
    )
    return merged, cards


def summarise(card: ScoreCard) -> tuple[float, str]:
    aggregate = weighted_aggregate(card.conceptual.score, card.cultural.score, card.visual.score)
    return aggregate, tier_for(aggregate)


def _as_card(component: ComponentScore) -> ScoreCard:
    return ScoreCard(
        conceptual=component.conceptual,
        cultural=component.cultural,
        visual=component.visual,
    )


def counted_card(assessment: ImageAssessment) -> tuple[ScoreCard, int]:
    """The highest card and its component index. -1 is the overall card.

    An equal aggregate stays with the overall card.
    """
    best = assessment.overall
    best_index = -1
    best_aggregate, _tier = summarise(best)
    for index, component in enumerate(assessment.components):
        card = _as_card(component)
        aggregate, _tier = summarise(card)
        if aggregate > best_aggregate:
            best = card
            best_index = index
            best_aggregate = aggregate
    return best, best_index


_PROFILE_BUCKETS = ("conceptual", "cultural", "visual", "materials")


def target_for(
    name_en: str, name_zh_hant: str, aliases: list[str], profile: object
) -> ArtifactTarget:
    """Names and the scoring buckets of the profile; calibration and hints are left out."""
    buckets: dict[str, tuple[str, ...]] = {}
    if isinstance(profile, dict):
        for key in _PROFILE_BUCKETS:
            raw = profile.get(key)
            if isinstance(raw, list):
                buckets[key] = tuple(str(line) for line in raw)
    return ArtifactTarget(names=(name_en, name_zh_hant, *aliases), profile=buckets)


def _dimension_fields(item: ItemDescription, title: str, description: str) -> dict[str, list[str]]:
    return {
        "conceptual": [item.likely_function, title, description],
        "cultural": [description, *item.visible_text, *item.markings],
        "visual": [*item.visual_features, *item.materials, description],
    }


def _lift_card(
    card: ScoreCard,
    *,
    item: ItemDescription,
    title: str,
    description: str,
    target: ArtifactTarget,
    config: SimilarityConfig,
) -> tuple[ScoreCard, dict[str, object]]:
    match = identity(title, target.names)
    named = squash(match, config.identity_centre, config.identity_steepness)
    fields = _dimension_fields(item, title, description)
    bullets = {
        "conceptual": list(target.profile.get("conceptual", ())),
        "cultural": list(target.profile.get("cultural", ())),
        "visual": [*target.profile.get("visual", ()), *target.profile.get("materials", ())],
    }
    lifted: dict[str, DimensionScore] = {}
    profile_scores: dict[str, float] = {}
    evidence: dict[str, float] = {}
    for name in ("conceptual", "cultural", "visual"):
        original: DimensionScore = getattr(card, name)
        similar = profile_similarity(fields[name], bullets[name])
        combined = noisy_or(named, squash(similar, config.profile_centre, config.profile_steepness))
        lifted[name] = DimensionScore(
            evidence=original.evidence,
            score=lift(original.score, combined, config.weight),
        )
        profile_scores[name] = round(similar, 3)
        evidence[name] = round(combined, 3)
    info: dict[str, object] = {
        "identity": round(match, 3),
        "profile": profile_scores,
        "evidence": evidence,
        "ai": {name: getattr(card, name).score for name in ("conceptual", "cultural", "visual")},
    }
    return ScoreCard(**lifted), info


def _folded(text: str) -> str:
    return "".join(text.casefold().split())


def _part_description(item: ItemDescription, title: str, index: int) -> str:
    for part in item.components:
        if _folded(part.title) == _folded(title):
            return part.description
    if index < len(item.components):
        return item.components[index].description
    return title


def apply_similarity(
    assessment: ImageAssessment,
    item: ItemDescription,
    target: ArtifactTarget,
    config: SimilarityConfig,
) -> tuple[ImageAssessment, dict[str, object]]:
    """Raise each card by its similarity to the hidden artifact. Scores never go down."""
    overall, overall_info = _lift_card(
        assessment.overall,
        item=item,
        title=item.title,
        description=item.description,
        target=target,
        config=config,
    )
    components: list[ComponentScore] = []
    part_info: list[dict[str, object]] = []
    for index, component in enumerate(assessment.components):
        card, info = _lift_card(
            _as_card(component),
            item=item,
            title=component.title,
            description=_part_description(item, component.title, index),
            target=target,
            config=config,
        )
        components.append(
            ComponentScore(
                title=component.title,
                conceptual=card.conceptual,
                cultural=card.cultural,
                visual=card.visual,
            )
        )
        part_info.append({"label": component.title, **info})
    breakdown: dict[str, object] = {"overall": overall_info, "parts": part_info}
    return ImageAssessment(overall=overall, components=components), breakdown


def _part_row(label: str, card: ScoreCard, *, counted: bool) -> dict[str, object]:
    aggregate, tier = summarise(card)
    return {
        "label": label,
        "counted": counted,
        "conceptual": card.conceptual.score,
        "cultural": card.cultural.score,
        "visual": card.visual.score,
        "aggregate": aggregate,
        "tier": tier,
    }


def evidence_for(assessment: ImageAssessment, index: int) -> dict[str, object]:
    winner = assessment.overall if index < 0 else _as_card(assessment.components[index])
    rows = [_part_row("overall", assessment.overall, counted=index < 0)]
    for offset, component in enumerate(assessment.components):
        rows.append(_part_row(component.title, _as_card(component), counted=offset == index))
    return {
        "conceptual": winner.conceptual.evidence,
        "cultural": winner.cultural.evidence,
        "visual": winner.visual.evidence,
        "parts": rows,
    }
