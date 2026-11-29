"""Write a generated picture for each hidden artifact that does not have one yet."""

from __future__ import annotations

import asyncio
from pathlib import Path

from app.config import SERVER_ROOT, get_settings
from app.core.orchestrator import EmptyFinder
from app.corpus import CorpusArtifact, load_corpus
from app.providers.base import ImageGen
from app.providers.registry import image_for
from app.safety.faces import FaceFinder
from app.safety.generated import render_without_faces

COLOUR_FIELD_LICENCE = "Project-generated stand-in colour field, not a photograph of the object."
GENERATED_LICENCE = "Project-generated picture of the object, not a photograph."


def note_generated_picture(yaml_path: Path) -> None:
    text = yaml_path.read_text(encoding="utf-8")
    if COLOUR_FIELD_LICENCE not in text:
        return
    yaml_path.write_text(text.replace(COLOUR_FIELD_LICENCE, GENERATED_LICENCE), encoding="utf-8")


def image_prompt(artifact: CorpusArtifact) -> str:
    traits = ", ".join(artifact.profile.get("visual", []))
    summary = " ".join(artifact.reveal.summary.split())
    visible = f" Visible traits: {traits}." if traits else ""
    return (
        f"A single {artifact.name.en}, photographed alone on a plain background."
        f"{visible} {summary} "
        "No people, no faces, no hands, no writing, no watermark."
    )


def needs_picture(image_path: Path, yaml_path: Path | None) -> bool:
    if not image_path.is_file():
        return True
    if yaml_path is None or not yaml_path.is_file():
        return False
    return COLOUR_FIELD_LICENCE in yaml_path.read_text(encoding="utf-8")


async def write_missing_images(
    artifacts: list[CorpusArtifact],
    directory: Path,
    *,
    generator: ImageGen,
    finder: FaceFinder,
    threshold: float,
    timeout_s: float,
    yaml_dir: Path | None = None,
) -> list[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for artifact in artifacts:
        path = directory / f"{artifact.id}.jpg"
        yaml_path = None if yaml_dir is None else yaml_dir / f"{artifact.id}.yaml"
        if not needs_picture(path, yaml_path):
            continue
        print(f"rendering {artifact.id}", flush=True)
        data = await render_without_faces(
            generator,
            finder,
            prompt=image_prompt(artifact),
            title=artifact.name.en,
            threshold=threshold,
            timeout_s=timeout_s,
        )
        path.write_bytes(data)
        written.append(path)
    return written


def main() -> None:
    settings = get_settings()
    written = asyncio.run(
        write_missing_images(
            load_corpus(),
            SERVER_ROOT / "corpus" / "images",
            generator=image_for(settings),
            finder=EmptyFinder(),
            threshold=settings.face_score_threshold,
            timeout_s=max(settings.image_timeout_s, 3600),
            yaml_dir=SERVER_ROOT / "corpus" / "artifacts",
        )
    )
    artifacts = SERVER_ROOT / "corpus" / "artifacts"
    for path in written:
        note_generated_picture(artifacts / f"{path.stem}.yaml")
    print(f"wrote {len(written)} images")


if __name__ == "__main__":
    main()
