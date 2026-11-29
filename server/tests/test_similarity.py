import re

import pytest
from app.config import get_settings
from app.core.similarity import (
    identity,
    lift,
    noisy_or,
    profile_similarity,
    squash,
    stem,
    stems,
)
from app.corpus import CorpusArtifact, load_corpus
from hypothesis import given
from hypothesis import strategies as st

_LION = ["Lion dance head", "醒獅頭", "southern lion head", "festival beast head"]
_DIMENSIONS = ("conceptual", "cultural", "visual")


def test_inflections_share_a_stem() -> None:
    assert stem("dancing") == stem("dance") == stem("dances")
    assert stem("tiles") == stem("tile")
    assert stem("offerings") == stem("offering")
    assert stem("glass") == "glass"


def test_chinese_names_become_bigrams() -> None:
    assert stems("醒獅頭") == ["醒獅", "獅頭"]


def test_the_lion_titles_match_by_meaning_not_order() -> None:
    assert identity("Dancing Lion Head", _LION) == pytest.approx(1.0)
    assert identity("Lion head", _LION) >= 0.75
    assert identity("mascot costume head", _LION) < 0.5
    assert identity("stone lion statue", _LION) < 0.5
    assert identity("red paper lantern", _LION) < 0.1


def test_profile_similarity_is_a_cosine() -> None:
    bullets = ["a hinged jaw with a movable tongue"]
    assert profile_similarity(["hinged jaw", "movable tongue"], bullets) > 0.5
    assert profile_similarity(["porcelain bowl"], bullets) == 0.0
    assert profile_similarity([], bullets) == 0.0


def test_squash_keeps_its_end_points() -> None:
    assert squash(0.0, 0.6, 12) == pytest.approx(0.0)
    assert squash(1.0, 0.6, 12) == pytest.approx(1.0)
    assert squash(0.3, 0.6, 12) < 0.05


def test_the_lion_head_part_lifts_from_3_8() -> None:
    evidence = squash(identity("Lion head", _LION), 0.6, 12)
    assert lift(3.8, evidence, 0.85) >= 7.5


_score = st.floats(min_value=0, max_value=10, allow_nan=False)
_unit = st.floats(min_value=0, max_value=1, allow_nan=False)


@given(_score, _unit, _unit)
def test_lift_never_lowers_and_stays_in_bounds(ai: float, evidence: float, weight: float) -> None:
    value = lift(ai, evidence, weight)
    assert round(ai, 1) - 0.05 <= value <= 10.0
    assert value >= round(10 * weight * evidence, 1) - 0.1


@given(_score, _unit, _unit, _unit)
def test_lift_is_monotone(ai: float, low: float, high: float, weight: float) -> None:
    low, high = sorted((low, high))
    assert lift(ai, low, weight) <= lift(ai, high, weight)
    assert lift(min(ai, 9.0), high, weight) <= lift(min(ai, 9.0) + 1, high, weight)


@given(_unit, _unit)
def test_noisy_or_is_at_least_each_signal(left: float, right: float) -> None:
    combined = noisy_or(left, right)
    assert combined >= max(left, right) - 1e-12
    assert combined <= 1.0


def _variant(name: str) -> str:
    """Reverse the word order and pluralise the longer words."""
    words = re.findall(r"[A-Za-z0-9]+", name)
    return " ".join(w if len(w) < 4 or w.lower().endswith("s") else f"{w}s" for w in words[::-1])


def _names(artifact: CorpusArtifact) -> list[str]:
    return [artifact.name.en, artifact.name.zh_hant, *artifact.aliases]


def test_every_artifact_recognises_its_own_names() -> None:
    line = get_settings().scoring.similarity.win_identity
    for artifact in load_corpus():
        for name in [artifact.name.en, *artifact.aliases]:
            variant = _variant(name)
            if not variant:
                continue
            assert identity(variant, _names(artifact)) >= line, (artifact.id, variant)


def test_no_artifact_name_wins_for_another_artifact() -> None:
    corpus = load_corpus()
    line = get_settings().scoring.similarity.win_identity
    for artifact in corpus:
        for other in corpus:
            if other.id == artifact.id:
                continue
            for name in [other.name.en, *other.aliases]:
                assert identity(name, _names(artifact)) < line, (artifact.id, name)


def test_the_lift_stays_near_the_hand_calibrated_scores() -> None:
    """The floor the lift guarantees never sits more than two points above a calibrated score."""
    config = get_settings().scoring.similarity
    for artifact in load_corpus():
        names = _names(artifact)
        for calibration in artifact.calibration:
            named = squash(
                identity(calibration.item, names), config.identity_centre, config.identity_steepness
            )
            for dimension in _DIMENSIONS:
                bullets = list(artifact.profile.get(dimension, []))
                if dimension == "visual":
                    bullets += artifact.profile.get("materials", [])
                similar = squash(
                    profile_similarity([calibration.item], bullets),
                    config.profile_centre,
                    config.profile_steepness,
                )
                floor = 10 * config.weight * noisy_or(named, similar)
                assert floor <= calibration.expected[dimension] + 2.0, (
                    artifact.id,
                    calibration.item,
                    dimension,
                    round(floor, 1),
                )
