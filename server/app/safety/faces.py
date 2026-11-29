from pathlib import Path
from typing import Protocol, runtime_checkable

from PIL import Image

from app.api.errors import APIError


@runtime_checkable
class FaceFinder(Protocol):
    def scores(self, image: Image.Image) -> list[float]: ...


def center_crop(image: Image.Image) -> Image.Image:
    width, height = image.size
    return image.crop((width // 4, height // 4, (3 * width) // 4, (3 * height) // 4))


def reject_faces(image: Image.Image, finder: FaceFinder, *, threshold: float) -> None:
    found = [
        score
        for view in (image, center_crop(image))
        for score in finder.scores(view)
        if score >= threshold
    ]
    if found:
        raise APIError(
            422,
            "FACE_DETECTED",
            "A face was detected",
            detail="MobiClues only accepts photos of objects. Retake it without people in frame.",
        )


class YuNetFinder:
    """OpenCV YuNet. The model file is local; this never calls a cloud API."""

    def __init__(self, model_path: Path, *, min_px: int) -> None:
        self.model_path = model_path
        self.min_px = min_px

    def scores(self, image: Image.Image) -> list[float]:
        if not self.model_path.is_file():
            raise APIError(503, "AI_UNAVAILABLE", "The face detector model is not installed")
        import cv2  # type: ignore[import-not-found, unused-ignore]
        import numpy as np

        array = np.array(image.convert("RGB"))
        bgr = cv2.cvtColor(array, cv2.COLOR_RGB2BGR)
        height, width = bgr.shape[:2]
        detector = cv2.FaceDetectorYN.create(
            str(self.model_path),
            "",
            (width, height),
            self.min_px / max(height, 1),
            0.6,
            5000,
            0,
            0,
        )
        _, faces = detector.detect(bgr)
        if faces is None:
            return []
        return [float(row[-1]) for row in faces]
