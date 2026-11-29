from app.api.errors import APIError
from app.safety.faces import reject_faces
from PIL import Image


class _Finder:
    def __init__(self, found: list[float]) -> None:
        self.found = found

    def scores(self, image: Image.Image) -> list[float]:
        del image
        return self.found


def test_a_face_score_rejects_before_any_model() -> None:
    image = Image.new("RGB", (32, 32), (1, 1, 1))
    try:
        reject_faces(image, _Finder([0.91]), threshold=0.6)
    except APIError as exc:
        assert exc.code == "FACE_DETECTED"
        assert exc.status == 422
    else:
        raise AssertionError("expected a face rejection")


def test_a_low_score_is_kept() -> None:
    image = Image.new("RGB", (32, 32), (1, 1, 1))
    reject_faces(image, _Finder([0.2]), threshold=0.6)
