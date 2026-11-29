import io

from PIL import Image, UnidentifiedImageError

from app.api.errors import APIError

_JPEG = b"\xff\xd8\xff"
_HEIC_BRANDS = {b"heic", b"heif", b"mif1", b"heix", b"heim", b"hevc"}


def _reject(status: int, code: str, title: str) -> APIError:
    return APIError(status, code, title)


def sniff_media(data: bytes) -> str:
    if data.startswith(_JPEG):
        return "jpeg"
    if len(data) >= 12 and data[4:8] == b"ftyp" and data[8:12] in _HEIC_BRANDS:
        return "heic"
    raise _reject(415, "UNSUPPORTED_MEDIA", "That file is not a photo")


def open_image(
    data: bytes,
    *,
    max_bytes: int,
    max_long_side: int,
    max_pixels: int,
) -> Image.Image:
    if len(data) > max_bytes:
        raise _reject(413, "IMAGE_TOO_LARGE", "That photo is too large")
    kind = sniff_media(data)
    if kind == "heic":
        import pillow_heif

        pillow_heif.register_heif_opener()
    previous = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = max_pixels
    try:
        try:
            with Image.open(io.BytesIO(data)) as probe:
                probe.verify()
            image = Image.open(io.BytesIO(data))
            image.load()
        except (UnidentifiedImageError, OSError, ValueError, SyntaxError) as exc:
            raise _reject(422, "IMAGE_UNPARSEABLE", "That photo could not be read") from exc
    finally:
        Image.MAX_IMAGE_PIXELS = previous
    width, height = image.size
    if max(width, height) > max_long_side or width * height > max_pixels:
        raise _reject(413, "IMAGE_TOO_LARGE", "That photo is too large")
    return image


def reencode_jpeg(image: Image.Image, *, quality: int) -> bytes:
    """Write a new sRGB JPEG so camera metadata cannot ride along."""
    clean = Image.new("RGB", image.size)
    clean.paste(image.convert("RGB"))
    buffer = io.BytesIO()
    clean.save(buffer, format="JPEG", quality=quality)
    return buffer.getvalue()
