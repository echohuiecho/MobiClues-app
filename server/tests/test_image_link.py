import asyncio
from collections.abc import Callable

import httpx
import pytest
from app.api.errors import APIError
from app.core.image_link import fetch_public_image

PUBLIC = "https://example.com/tin.jpg"


def _public(_host: str) -> list[str]:
    return ["93.184.216.34"]


def _run(
    url: str,
    *,
    max_bytes: int = 1000,
    transport: httpx.AsyncBaseTransport | None = None,
    resolve: Callable[[str], list[str]] | None = None,
) -> bytes:
    lookup = resolve or _public
    return asyncio.run(
        fetch_public_image(
            url,
            max_bytes=max_bytes,
            timeout_s=1,
            transport=transport,
            resolve=lookup,
        )
    )


def test_http_and_private_addresses_are_refused() -> None:
    with pytest.raises(APIError) as http_error:
        _run("http://example.com/tin.jpg")
    assert http_error.value.status == 422
    for address in ("127.0.0.1", "10.1.1.1", "169.254.1.1"):

        def blocked_host(_host: str, address: str = address) -> list[str]:
            return [address]

        with pytest.raises(APIError) as blocked:
            _run(PUBLIC, resolve=blocked_host)
        assert blocked.value.status == 422


def test_a_non_image_and_an_oversized_body_are_refused() -> None:
    def handler(status_body: bytes, media: str, length: str | None) -> httpx.MockTransport:
        def _respond(_request: httpx.Request) -> httpx.Response:
            headers = {"content-type": media}
            if length is not None:
                headers["content-length"] = length
            return httpx.Response(200, headers=headers, content=status_body)

        return httpx.MockTransport(_respond)

    with pytest.raises(APIError) as text:
        _run(PUBLIC, transport=handler(b"hello", "text/plain", None))
    assert text.value.status == 422
    with pytest.raises(APIError) as huge:
        _run(
            PUBLIC,
            max_bytes=8,
            transport=handler(b"0123456789", "image/jpeg", "9"),
        )
    assert huge.value.status == 413
