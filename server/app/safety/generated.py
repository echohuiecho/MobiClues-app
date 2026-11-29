import io

from PIL import Image, ImageDraw

from app.api.errors import APIError
from app.providers.base import ImageGen
from app.safety.faces import FaceFinder, reject_faces
from app.safety.images import open_image


def placeholder_card(title: str) -> bytes:
    image = Image.new("RGB", (256, 256), (70, 78, 92))
    drawing = ImageDraw.Draw(image)
    drawing.text((16, 120), title[:40], fill=(255, 255, 255))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=85)
    return buffer.getvalue()


def _has_face(data: bytes, finder: FaceFinder, threshold: float) -> bool:
    try:
        image = open_image(data, max_bytes=8_000_000, max_long_side=4096, max_pixels=20_000_000)
        reject_faces(image, finder, threshold=threshold)
    except APIError as exc:
        return exc.code == "FACE_DETECTED"
    return False


async def render_without_faces(
    generator: ImageGen,
    finder: FaceFinder,
    *,
    prompt: str,
    title: str,
    threshold: float,
    timeout_s: float,
) -> bytes:
    first = await generator.render(prompt=prompt, timeout_s=timeout_s)
    if not _has_face(first.data, finder, threshold):
        return first.data
    second = await generator.render(prompt=f"{prompt}. no people", timeout_s=timeout_s)
    if not _has_face(second.data, finder, threshold):
        return second.data
    return placeholder_card(title)
