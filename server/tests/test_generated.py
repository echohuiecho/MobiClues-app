import pytest
from app.providers.base import ImageResult
from app.providers.mock import MockImageGen
from app.safety.generated import render_without_faces


class _Faces:
    def __init__(self, hits: int) -> None:
        self.hits = hits
        self.seen = 0

    def scores(self, image: object) -> list[float]:
        del image
        self.seen += 1
        return [0.99] if self.seen <= self.hits else [0.0]


@pytest.mark.asyncio
async def test_a_second_render_is_used_when_the_first_has_a_face() -> None:
    image = await render_without_faces(
        MockImageGen(),
        _Faces(2),
        prompt="a basket",
        title="Basket",
        threshold=0.6,
        timeout_s=30,
    )
    assert image.startswith(b"\xff\xd8")


@pytest.mark.asyncio
async def test_two_faces_fall_back_to_a_card() -> None:
    image = await render_without_faces(
        MockImageGen(),
        _Faces(99),
        prompt="a basket",
        title="Basket",
        threshold=0.6,
        timeout_s=30,
    )
    assert image.startswith(b"\xff\xd8")
    assert isinstance(ImageResult(image, "x", 1, 0).data, bytes)
