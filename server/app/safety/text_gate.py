from app.agents.schemas import ItemDescription
from app.api.errors import APIError
from app.safety.pii import reject_pii

_LIVING = {"person", "animal"}


def guard_description(item: ItemDescription, ocr_text: list[str]) -> None:
    if item.contains_person or item.subject_type in _LIVING:
        raise APIError(
            422,
            "NOT_INANIMATE",
            "That is not an object",
            detail="Retake it without a person or a pet in frame.",
        )
    if item.unsafe:
        raise APIError(422, "UNSAFE_CONTENT", "That photo can't be used")
    reject_pii([*item.visible_text, *ocr_text])
