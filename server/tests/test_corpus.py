import pytest
from app.config import reset_settings
from app.corpus import load_corpus
from app.db.models import Artifact
from app.db.session import get_engine, reset_engine
from pydantic import ValidationError
from scripts.seed import seed
from sqlalchemy import func, select
from sqlalchemy.orm import Session


def test_five_artifacts_seed_and_repeat(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'seed.db'}")
    reset_settings()
    reset_engine()
    assert seed() == 48
    assert seed() == 48
    with Session(get_engine()) as session:
        count = session.scalar(select(func.count()).select_from(Artifact))
        easy = session.scalar(
            select(func.count()).select_from(Artifact).where(Artifact.difficulty == "easy")
        )
    assert count == 48
    assert easy == 24


def test_each_theme_has_six_easy_artifacts() -> None:
    easy: dict[str, int] = {}
    for artifact in load_corpus():
        if artifact.difficulty == "easy":
            easy[artifact.theme] = easy.get(artifact.theme, 0) + 1
    assert easy == {
        "food-culture": 6,
        "street-life": 6,
        "festivals-and-rituals": 6,
        "craft-and-trade": 6,
    }


def test_artifacts_do_not_share_hints() -> None:
    clues: dict[str, str] = {}
    phrases: dict[str, str] = {}
    reveals: dict[str, str] = {}
    for artifact in load_corpus():
        for clue in artifact.clue_ladder:
            previous = clues.get(clue)
            assert previous is None, f"{artifact.id} shares a clue with {previous}"
            clues[clue] = artifact.id
        for bucket in artifact.profile.values():
            for phrase in bucket:
                previous = phrases.get(phrase)
                assert previous is None, f"{artifact.id} shares a profile line with {previous}"
                phrases[phrase] = artifact.id
        summary = " ".join(artifact.reveal.summary.split())
        previous = reveals.get(summary)
        assert previous is None, f"{artifact.id} shares a reveal with {previous}"
        reveals[summary] = artifact.id


def test_a_clue_that_names_the_artifact_is_refused() -> None:
    artifact = load_corpus()[0]
    payload = artifact.model_dump()
    payload["clue_ladder"] = [artifact.name.en, "two", "three", "four", "five"]
    from app.corpus import CorpusArtifact

    with pytest.raises(ValidationError):
        CorpusArtifact.model_validate(payload)
