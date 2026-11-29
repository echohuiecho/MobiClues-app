"""Decide whether a photo title names the hidden artifact, or another one."""

from __future__ import annotations

from difflib import SequenceMatcher

from app.config import get_settings
from app.core.similarity import identity, stems


def _folded(text: str) -> str:
    return "".join(text.casefold().split())


def _fuzzy_ratio(title: str, name: str) -> float:
    left, right = _folded(title), _folded(name)
    if not left or not right:
        return 0.0
    return SequenceMatcher(None, left, right).ratio()


def _name_inside(title: str, name: str) -> bool:
    """True when every content token of the name sits inside the longer title."""
    needed = set(stems(name))
    if not needed:
        return False
    return needed <= set(stems(title))


def names_match(
    title: str, name: str, aliases: list[str], *, threshold: float | None = None
) -> bool:
    """Match a title to the artifact's names by identity, containment, or fuzzy ratio."""
    settings = get_settings().scoring.similarity
    line = settings.win_identity if threshold is None else threshold
    names = [name, *aliases]
    if identity(title, names) >= line:
        return True
    if any(_name_inside(title, candidate) for candidate in names if candidate):
        return True
    fuzzy = settings.win_fuzzy
    return any(_fuzzy_ratio(title, candidate) >= fuzzy for candidate in names if candidate)


def capture_wins(
    aggregate: float,
    *,
    threshold: float,
    certain: float,
    title: str,
    name: str,
    aliases: list[str],
) -> bool:
    """Above the certain line the photo passes. Between the lines it must name the artifact."""
    if aggregate > certain:
        return True
    return aggregate > threshold and names_match(title, name, aliases)


def matches_other_artifact(titles: list[str], *, hidden_id: str) -> bool:
    """True when any title names a published corpus artifact that is not the hidden one."""
    from app.corpus import load_corpus

    line = get_settings().scoring.similarity.win_identity
    for artifact in load_corpus():
        if artifact.id == hidden_id:
            continue
        names = [artifact.name.en, artifact.name.zh_hant, *artifact.aliases]
        for title in titles:
            if not title:
                continue
            if identity(title, names) >= line:
                return True
            if any(_name_inside(title, candidate) for candidate in names if candidate):
                return True
    return False


def tier_for_capture(
    natural_tier: str,
    *,
    titles: list[str],
    hidden_id: str,
    won: bool,
) -> str:
    """Wins and unknown objects keep a rarity; a known wrong artifact becomes Uncertain."""
    if won:
        return natural_tier
    if matches_other_artifact(titles, hidden_id=hidden_id):
        return "U"
    return natural_tier
