from app.config import reset_settings
from app.core.score_cache import lookup_score, store_score
from app.db.session import get_engine, reset_engine
from scripts.seed import seed
from sqlalchemy.orm import Session


def test_the_same_image_replays_the_same_score(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'cache.db'}")
    reset_settings()
    reset_engine()
    seed()
    payload = {"conceptual": 7, "cultural": 6.5, "visual": 4, "aggregate": 6.1, "tier": "SR"}
    with Session(get_engine()) as database:
        assert (
            lookup_score(
                database,
                image_sha256="abc",
                artifact_id="bamboo-dim-sum-steamer",
                prompt_version="v1",
                model_id="mock-text",
            )
            is None
        )
        store_score(
            database,
            image_sha256="abc",
            artifact_id="bamboo-dim-sum-steamer",
            prompt_version="v1",
            model_id="mock-text",
            result=payload,
        )
        again = lookup_score(
            database,
            image_sha256="abc",
            artifact_id="bamboo-dim-sum-steamer",
            prompt_version="v1",
            model_id="mock-text",
        )
    assert again == payload
