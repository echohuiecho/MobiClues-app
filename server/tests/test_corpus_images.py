from app.core.orchestrator import EmptyFinder
from app.corpus import load_corpus
from app.providers.mock import MockImageGen
from scripts.render_corpus_images import image_prompt


def test_prompt_names_the_object_and_excludes_people() -> None:
    artifact = load_corpus()[0]
    prompt = image_prompt(artifact)
    assert artifact.name.en in prompt
    assert "plain background" in prompt
    assert "No people" in prompt


def _storage_setup(tmp_path):  # type: ignore[no-untyped-def]
    from app.config import get_settings
    from app.db.session import get_engine
    from app.storage.store import LocalBlobStore
    from scripts.seed import upgrade_database
    from sqlalchemy.orm import Session

    upgrade_database()
    return LocalBlobStore(tmp_path / "blobs"), get_settings(), lambda: Session(get_engine())


async def test_storage_mode_saves_missing_pictures_and_logs_each_call(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from app.db.models import AICall
    from app.storage.artifact_images import artifact_key
    from scripts.render_corpus_images import upload_missing_images
    from sqlalchemy import select

    store, settings, sessions = _storage_setup(tmp_path)
    first, second, third = load_corpus()[:3]
    store.put(artifact_key(first.id), b"already there")
    saved = await upload_missing_images(
        [first, second, third],
        store,
        generator=MockImageGen(),
        finder=EmptyFinder(),
        settings=settings,
        session_factory=sessions,
        limit=1,
    )
    assert saved == [second.id]
    assert store.get(artifact_key(first.id)) == b"already there"
    picture = store.get(artifact_key(second.id))
    assert picture is not None and picture.startswith(b"\xff\xd8")
    assert not store.exists(artifact_key(third.id))
    with sessions() as db:
        calls = db.scalars(select(AICall)).all()
    assert [(call.agent, call.turn_id) for call in calls] == [("image", None)]


async def test_storage_mode_stops_at_the_budget_cap(tmp_path) -> None:  # type: ignore[no-untyped-def]
    import pytest
    from app.api.errors import APIError
    from scripts.render_corpus_images import upload_missing_images

    store, settings, sessions = _storage_setup(tmp_path)
    broke = settings.model_copy(update={"daily_usd_cap": 0.0})
    with pytest.raises(APIError) as error:
        await upload_missing_images(
            load_corpus()[:1],
            store,
            generator=MockImageGen(),
            finder=EmptyFinder(),
            settings=broke,
            session_factory=sessions,
        )
    assert error.value.code == "BUDGET_EXCEEDED"
    assert not store.exists(f"artifacts/{load_corpus()[0].id}.jpg")


class _PngImageGen:
    """Stands in for OpenAI, which returns PNG rather than JPEG."""

    async def render(self, *, prompt: str, size: str = "1024x1024", timeout_s: float):  # type: ignore[no-untyped-def]
        import io

        from app.providers.base import ImageResult
        from PIL import Image

        buffer = io.BytesIO()
        Image.new("RGBA", (64, 64), (200, 120, 40, 255)).save(buffer, format="PNG")
        return ImageResult(
            data=buffer.getvalue(), model_id="gpt-image-test", latency_ms=1, est_cost_usd=0.04
        )


async def test_storage_mode_turns_a_png_reply_into_a_jpeg(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from app.storage.artifact_images import artifact_key
    from scripts.render_corpus_images import upload_missing_images

    store, settings, sessions = _storage_setup(tmp_path)
    artifact = load_corpus()[0]
    await upload_missing_images(
        [artifact],
        store,
        generator=_PngImageGen(),
        finder=EmptyFinder(),
        settings=settings,
        session_factory=sessions,
    )
    picture = store.get(artifact_key(artifact.id))
    assert picture is not None and picture.startswith(b"\xff\xd8")
