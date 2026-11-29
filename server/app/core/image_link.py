"""Fetch one public https image. Private and loopback addresses are refused."""

import ipaddress
import socket
from collections.abc import Callable
from urllib.parse import urlsplit

import httpx

from app.api.errors import APIError


def _addresses(host: str) -> list[str]:
    try:
        found = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        raise APIError(422, "VALIDATION_ERROR", "That link could not be reached") from exc
    return [str(item[4][0]) for item in found]


def assert_public_https(url: str, resolve: Callable[[str], list[str]] = _addresses) -> str:
    parsed = urlsplit(url.strip())
    if parsed.scheme != "https" or not parsed.hostname:
        raise APIError(422, "VALIDATION_ERROR", "Use an https image link")
    if parsed.username or parsed.password:
        raise APIError(422, "VALIDATION_ERROR", "That link is not a public image")
    for raw in resolve(parsed.hostname):
        address = ipaddress.ip_address(raw)
        blocked = (
            address.is_private
            or address.is_loopback
            or address.is_link_local
            or address.is_reserved
            or address.is_multicast
            or address.is_unspecified
        )
        if blocked:
            raise APIError(422, "VALIDATION_ERROR", "That link is not a public image")
    return url


async def fetch_public_image(
    url: str,
    *,
    max_bytes: int,
    timeout_s: float,
    transport: httpx.AsyncBaseTransport | None = None,
    resolve: Callable[[str], list[str]] = _addresses,
) -> bytes:
    public = assert_public_https(url, resolve)
    timeout = httpx.Timeout(timeout_s)
    async with httpx.AsyncClient(
        transport=transport,
        timeout=timeout,
        follow_redirects=False,
    ) as client:
        async with client.stream("GET", public) as response:
            if response.status_code != 200:
                raise APIError(422, "VALIDATION_ERROR", "That link did not return an image")
            media = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            if not media.startswith("image/"):
                raise APIError(422, "VALIDATION_ERROR", "That link is not an image")
            claimed = response.headers.get("content-length")
            if claimed is not None and claimed.isdigit() and int(claimed) > max_bytes:
                raise APIError(413, "IMAGE_TOO_LARGE", "That photo is too large")
            chunks: list[bytes] = []
            total = 0
            async for chunk in response.aiter_bytes():
                total += len(chunk)
                if total > max_bytes:
                    raise APIError(413, "IMAGE_TOO_LARGE", "That photo is too large")
                chunks.append(chunk)
    if not chunks:
        raise APIError(422, "VALIDATION_ERROR", "That link did not return an image")
    return b"".join(chunks)
