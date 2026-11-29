import pytest
from app.agents.schemas import ItemDescription
from app.api.errors import APIError
from app.safety.text_gate import guard_description


def _item(**overrides: object) -> ItemDescription:
    payload: dict[str, object] = {
        "subject_type": "object",
        "contains_person": False,
        "unsafe": False,
        "title": "Mug",
        "materials": ["ceramic"],
        "markings": [],
        "visible_text": [],
        "visual_features": ["handle"],
        "likely_function": "holding a drink",
        "description": (
            "A thick ceramic mug with a sturdy handle and a plain matte body, "
            "sitting on a wooden table beside a window in ordinary daylight."
        ),
    }
    payload.update(overrides)
    return ItemDescription.model_validate(payload)


def test_people_pets_and_unsafe_items_are_refused() -> None:
    with pytest.raises(APIError) as person:
        guard_description(
            _item(
                contains_person=True,
                components=[{"title": "Tiles", "description": "A stack of tiles."}],
            ),
            [],
        )
    assert person.value.code == "NOT_INANIMATE"
    with pytest.raises(APIError) as pet:
        guard_description(_item(subject_type="animal"), [])
    assert pet.value.code == "NOT_INANIMATE"
    with pytest.raises(APIError) as unsafe:
        guard_description(_item(unsafe=True), [])
    assert unsafe.value.code == "UNSAFE_CONTENT"


@pytest.mark.parametrize("subject_type", ["object", "screen", "document", "scene"])
def test_screens_documents_and_scenes_are_allowed(subject_type: str) -> None:
    guard_description(
        _item(
            subject_type=subject_type,
            components=[{"title": "Tiles", "description": "A stack of tiles."}],
        ),
        [],
    )


def test_writing_on_the_object_is_checked_for_personal_data() -> None:
    with pytest.raises(APIError) as found:
        guard_description(_item(visible_text=["A123456(7)"]), [])
    assert found.value.code == "PII_DETECTED"
