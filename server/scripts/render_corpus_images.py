"""Draw a picture for each corpus artifact that has none in the blob store yet.

Pictures go to the blob store (Supabase Storage when hosted) as `artifacts/{id}.jpg`.
Every image call is recorded in `ai_calls`, and the run stops at the daily budget cap.
"""

from __future__ import annotations

import argparse
import asyncio
import io
from collections.abc import Callable
from datetime import UTC, datetime

from PIL import Image
from sqlalchemy.orm import Session

from app.api.errors import APIError
from app.config import Settings, get_settings
from app.core.budget import ensure_budget
from app.core.ids import uuid7
from app.core.orchestrator import EmptyFinder
from app.corpus import CorpusArtifact, load_corpus
from app.db.models import AICall
from app.db.session import get_engine
from app.providers.base import ImageGen, ImageResult
from app.providers.registry import image_for
from app.safety.faces import FaceFinder
from app.safety.generated import render_without_faces
from app.safety.images import reencode_jpeg
from app.storage.artifact_images import artifact_key, save_artifact_image
from app.storage.store import BlobStore, get_blob_store

def image_prompt(artifact: CorpusArtifact) -> str:
    traits = ", ".join(artifact.profile.get("visual", []))
    summary = " ".join(artifact.reveal.summary.split())
    visible = f" Visible traits: {traits}." if traits else ""
    return (
        f"A single {artifact.name.en}, photographed alone on a plain background."
        f"{visible} {summary} "
        "No people, no faces, no hands, no writing, no watermark."
    )


class RecordingImageGen:
    """Passes calls through and keeps each result, so every image call can be logged."""

    def __init__(self, inner: ImageGen) -> None:
        self.inner = inner
        self.results: list[ImageResult] = []

    async def render(
        self, *, prompt: str, size: str = "1024x1024", timeout_s: float
    ) -> ImageResult:
        result = await self.inner.render(prompt=prompt, size=size, timeout_s=timeout_s)
        self.results.append(result)
        return result


def _image_call(result: ImageResult, provider: str) -> AICall:
    return AICall(
        id=uuid7(),
        turn_id=None,
        agent="image",
        provider=provider,
        model_id=result.model_id,
        prompt_version="corpus",
        temperature=0.0,
        latency_ms=result.latency_ms,
        input_tokens=0,
        output_tokens=0,
        est_cost_usd=result.est_cost_usd,
        outcome="ok",
        created_at=datetime.now(UTC),
    )


async def upload_missing_images(  # noqa: PLR0913
    artifacts: list[CorpusArtifact],
    store: BlobStore,
    *,
    generator: ImageGen,
    finder: FaceFinder,
    settings: Settings,
    session_factory: Callable[[], Session],
    limit: int | None = None,
) -> list[str]:
    """Render, check, and save a picture for each artifact with none in the store.

    The budget is read before each picture; the model call runs with no transaction open,
    and its `ai_calls` rows are committed afterwards in one short transaction.
    """
    provider = settings.provider("image")
    saved: list[str] = []
    for artifact in artifacts:
        if limit is not None and len(saved) >= limit:
            break
        if store.exists(artifact_key(artifact.id)):
            continue
        with session_factory() as db:
            ensure_budget(db, settings)
        print(f"rendering {artifact.id}", flush=True)
        recorder = RecordingImageGen(generator)
        try:
            data = await render_without_faces(
                recorder,
                finder,
                prompt=image_prompt(artifact),
                title=artifact.name.en,
                threshold=settings.face_score_threshold,
                timeout_s=settings.image_timeout_s,
            )
        finally:
            with session_factory() as db:
                db.add_all([_image_call(result, provider) for result in recorder.results])
                db.commit()
        if not recorder.results or data is not recorder.results[-1].data:
            print(f"skipped {artifact.id}: no picture without a face", flush=True)
            continue
        # Provider output (PNG from OpenAI), not a user upload: decode it and re-encode as JPEG.
        with Image.open(io.BytesIO(data)) as picture:
            image = picture.convert("RGB")
        save_artifact_image(store, artifact.id, reencode_jpeg(image, quality=settings.jpeg_quality))
        saved.append(artifact.id)
    return saved


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--limit", type=int, default=None, help="render at most this many")
    return parser.parse_args()


def main() -> None:
    arguments = _arguments()
    settings = get_settings()
    try:
        saved = asyncio.run(
            upload_missing_images(
                load_corpus(),
                get_blob_store(),
                generator=image_for(settings),
                finder=EmptyFinder(),
                settings=settings,
                session_factory=lambda: Session(get_engine()),
                limit=arguments.limit,
            )
        )
    except APIError as error:
        raise SystemExit(f"stopped: {error.code} {error.title}") from error
    print(f"saved {len(saved)} images to the {settings.blob_store} store")

if __name__ == "__main__":
    main()
