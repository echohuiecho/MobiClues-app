from difflib import SequenceMatcher

from app.agents.schemas import GuessVerdict
from app.config import get_settings
from app.core.similarity import identity
from app.db.models import Artifact


def _folded(text: str) -> str:
    return "".join(text.casefold().split())


def judge_guess(text: str, artifact: Artifact) -> GuessVerdict:
    folded = _folded(text)
    names = [
        artifact.name_en,
        artifact.name_zh_hant,
        *artifact.aliases,
    ]
    folded_names = [_folded(name) for name in names]
    if folded and folded in folded_names:
        return GuessVerdict(correct=True, method="alias", confidence=1)
    settings = get_settings().scoring.similarity
    if identity(text, names) >= settings.win_identity:
        return GuessVerdict(
            correct=True, method="fuzzy", confidence=round(settings.win_identity, 2)
        )
    best = max(
        (SequenceMatcher(None, folded, name).ratio() for name in folded_names if name),
        default=0.0,
    )
    if best >= settings.win_fuzzy:
        return GuessVerdict(correct=True, method="fuzzy", confidence=round(best, 2))
    return GuessVerdict(correct=False, method="llm", confidence=round(best, 2))
