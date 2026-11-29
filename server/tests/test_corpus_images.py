from app.core.orchestrator import EmptyFinder
from app.corpus import load_corpus
from app.providers.mock import MockImageGen
from scripts.render_corpus_images import (
    COLOUR_FIELD_LICENCE,
    GENERATED_LICENCE,
    image_prompt,
    needs_picture,
    note_generated_picture,
    write_missing_images,
)


def test_prompt_names_the_object_and_excludes_people() -> None:
    artifact = load_corpus()[0]
    prompt = image_prompt(artifact)
    assert artifact.name.en in prompt
    assert "plain background" in prompt
    assert "No people" in prompt


async def test_a_missing_image_is_written(tmp_path) -> None:  # type: ignore[no-untyped-def]
    artifact = load_corpus()[0]
    written = await write_missing_images(
        [artifact],
        tmp_path,
        generator=MockImageGen(),
        finder=EmptyFinder(),
        threshold=0.6,
        timeout_s=5,
    )
    assert written == [tmp_path / f"{artifact.id}.jpg"]
    assert written[0].read_bytes().startswith(b"\xff\xd8")


async def test_an_existing_image_is_left_alone(tmp_path) -> None:  # type: ignore[no-untyped-def]
    artifact = load_corpus()[0]
    path = tmp_path / f"{artifact.id}.jpg"
    path.write_bytes(b"keep")
    written = await write_missing_images(
        [artifact],
        tmp_path,
        generator=MockImageGen(),
        finder=EmptyFinder(),
        threshold=0.6,
        timeout_s=5,
    )
    assert written == []
    assert path.read_bytes() == b"keep"


def test_a_colour_field_still_needs_a_picture(tmp_path) -> None:  # type: ignore[no-untyped-def]
    image = tmp_path / "lantern.jpg"
    image.write_bytes(b"colour")
    yaml_path = tmp_path / "lantern.yaml"
    yaml_path.write_text(f"licence: {COLOUR_FIELD_LICENCE}\n", encoding="utf-8")
    assert needs_picture(image, yaml_path)
    yaml_path.write_text(f"licence: {GENERATED_LICENCE}\n", encoding="utf-8")
    assert not needs_picture(image, yaml_path)


def test_a_new_picture_replaces_the_colour_field_licence(tmp_path) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "lantern.yaml"
    path.write_text(f"licence: {COLOUR_FIELD_LICENCE}\n", encoding="utf-8")
    note_generated_picture(path)
    assert GENERATED_LICENCE in path.read_text(encoding="utf-8")
    assert COLOUR_FIELD_LICENCE not in path.read_text(encoding="utf-8")
