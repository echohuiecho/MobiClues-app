"""Deterministic similarity between a captured item and the hidden artifact.

The assessor model never sees the artifact's name, so this module supplies the missing
comparison: an identity score for titles against the artifact's names, and a TF-IDF cosine
for item fields against each profile bucket. Both are squashed into evidence in [0, 1] and
combined with the model score by a bounded noisy-OR that can only raise it.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache

_WORD = re.compile(r"[a-z0-9]+")
_CJK = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]+")

_STOPWORDS = frozenset(
    "a an and as at by for from in into is it its of on or the that this to with".split()
)


@dataclass(frozen=True)
class ArtifactTarget:
    """What the scorer compares against. Built from the artifact row before any model call."""

    names: tuple[str, ...]
    profile: Mapping[str, Sequence[str]] = field(default_factory=dict)


def stem(word: str) -> str:
    """A light suffix stemmer: plural first, then -ing/-ed/-er, then a trailing -e."""
    if word.endswith("ies") and len(word) > 4:
        word = word[:-3] + "y"
    elif word.endswith("es") and len(word) > 4:
        word = word[:-2]
    elif word.endswith("s") and not word.endswith("ss") and len(word) > 3:
        word = word[:-1]
    for suffix in ("ing", "ed", "er"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[: -len(suffix)]
            break
    if word.endswith("e") and len(word) > 3:
        word = word[:-1]
    return word


def stems(text: str) -> list[str]:
    """Stemmed content words, plus character bigrams for Chinese runs."""
    folded = text.casefold()
    tokens = [stem(word) for word in _WORD.findall(folded) if word not in _STOPWORDS]
    for run in _CJK.findall(folded):
        if len(run) == 1:
            tokens.append(run)
        else:
            tokens.extend(run[index : index + 2] for index in range(len(run) - 1))
    return tokens


def _corpus_documents() -> list[list[str]]:
    from app.corpus import load_corpus

    documents: list[list[str]] = []
    for artifact in load_corpus():
        text = [artifact.name.en, artifact.name.zh_hant, *artifact.aliases]
        for bucket in artifact.profile.values():
            text.extend(bucket)
        documents.append(stems(" ".join(text)))
    return documents


@lru_cache(maxsize=1)
def corpus_idf() -> dict[str, float]:
    """Smoothed IDF over the corpus artifacts: ln((N + 1) / (df + 1)) + 1."""
    try:
        documents = _corpus_documents()
    except (OSError, ValueError):
        return {}
    total = len(documents)
    frequency: Counter[str] = Counter()
    for document in documents:
        frequency.update(set(document))
    return {token: math.log((total + 1) / (count + 1)) + 1 for token, count in frequency.items()}


def _weight(token: str, idf: Mapping[str, float]) -> float:
    return idf.get(token, 1.0)


def _trigrams(tokens: Iterable[str]) -> set[str]:
    grams: set[str] = set()
    for token in tokens:
        padded = f"  {token} "
        grams.update(padded[index : index + 3] for index in range(len(padded) - 2))
    return grams


def _pair_identity(title: list[str], name: list[str], idf: Mapping[str, float]) -> float:
    left, right = set(title), set(name)
    if not left or not right:
        return 0.0
    shared = sum(_weight(token, idf) for token in left & right)
    total = sum(_weight(token, idf) for token in left) + sum(_weight(token, idf) for token in right)
    dice = 2 * shared / total
    grams_left, grams_right = _trigrams(left), _trigrams(right)
    jaccard = len(grams_left & grams_right) / len(grams_left | grams_right)
    return 0.7 * dice + 0.3 * jaccard


def identity(title: str, names: Iterable[str], idf: Mapping[str, float] | None = None) -> float:
    """The best IDF-weighted Dice plus trigram Jaccard match of a title against any name."""
    weights = corpus_idf() if idf is None else idf
    tokens = stems(title)
    return max((_pair_identity(tokens, stems(name), weights) for name in names), default=0.0)


def profile_similarity(
    fields: Iterable[str], bullets: Iterable[str], idf: Mapping[str, float] | None = None
) -> float:
    """TF-IDF cosine between the item's text and one profile bucket."""
    weights = corpus_idf() if idf is None else idf
    left = Counter(stems(" ".join(fields)))
    right = Counter(stems(" ".join(bullets)))
    if not left or not right:
        return 0.0
    vector_left = {token: count * _weight(token, weights) for token, count in left.items()}
    vector_right = {token: count * _weight(token, weights) for token, count in right.items()}
    dot = sum(value * vector_right.get(token, 0.0) for token, value in vector_left.items())
    norm = math.sqrt(sum(v * v for v in vector_left.values())) * math.sqrt(
        sum(v * v for v in vector_right.values())
    )
    return dot / norm if norm else 0.0


def _sigmoid(x: float) -> float:
    return 1 / (1 + math.exp(-x))


def squash(x: float, centre: float, steepness: float) -> float:
    """A logistic rescaled so that 0 maps to 0 and 1 maps to 1."""
    low = _sigmoid(-steepness * centre)
    high = _sigmoid(steepness * (1 - centre))
    value = (_sigmoid(steepness * (min(max(x, 0.0), 1.0) - centre)) - low) / (high - low)
    return min(max(value, 0.0), 1.0)


def noisy_or(*values: float) -> float:
    product = 1.0
    for value in values:
        product *= 1 - min(max(value, 0.0), 1.0)
    return 1 - product


def lift(ai: float, evidence: float, weight: float) -> float:
    """10 * (1 - (1 - ai/10) * (1 - weight * evidence)). Never below ai, never above 10."""
    ai_part = min(max(ai, 0.0), 10.0) / 10
    boost = min(max(weight, 0.0), 1.0) * min(max(evidence, 0.0), 1.0)
    return round(10 * noisy_or(ai_part, boost) + 1e-9, 1)
