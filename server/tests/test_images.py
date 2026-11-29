import io

from app.api.errors import APIError
from app.safety.images import open_image, reencode_jpeg
from PIL import Image

LIMITS = {"max_bytes": 4_194_304, "max_long_side": 2048, "max_pixels": 12_000_000}


def _jpeg(width: int = 8, height: int = 8) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (20, 40, 60)).save(buffer, format="JPEG")
    return buffer.getvalue()


def test_a_small_jpeg_opens() -> None:
    image = open_image(_jpeg(), **LIMITS)
    assert image.size == (8, 8)


def test_a_png_is_refused() -> None:
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), (1, 2, 3)).save(buffer, format="PNG")
    try:
        open_image(buffer.getvalue(), **LIMITS)
    except APIError as exc:
        assert exc.status == 415
        assert exc.code == "UNSUPPORTED_MEDIA"
    else:
        raise AssertionError("expected the png to be refused")


def test_a_broken_jpeg_is_unreadable() -> None:
    try:
        open_image(b"\xff\xd8\xff" + b"not-a-photo", **LIMITS)
    except APIError as exc:
        assert exc.code == "IMAGE_UNPARSEABLE"
    else:
        raise AssertionError("expected an unreadable photo")


def test_reencoding_drops_camera_metadata() -> None:
    source = Image.new("RGB", (8, 8), (9, 9, 9))
    exif = source.getexif()
    exif[271] = "SecretCamera"
    raw = io.BytesIO()
    source.save(raw, format="JPEG", exif=exif)
    opened = open_image(raw.getvalue(), **LIMITS)
    assert opened.getexif().get(271) == "SecretCamera"
    cleaned = reencode_jpeg(opened, quality=85)
    again = Image.open(io.BytesIO(cleaned))
    assert again.getexif().get(271) is None
    assert cleaned.startswith(b"\xff\xd8\xff")


def test_an_oversized_upload_is_refused() -> None:
    try:
        open_image(_jpeg(), max_bytes=10, max_long_side=2048, max_pixels=12_000_000)
    except APIError as exc:
        assert exc.status == 413
        assert exc.code == "IMAGE_TOO_LARGE"
    else:
        raise AssertionError("expected a size refusal")
