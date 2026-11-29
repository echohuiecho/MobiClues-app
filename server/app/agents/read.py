"""One repair attempt when a local model reply does not match the schema."""

from collections.abc import Awaitable, Callable

from pydantic import BaseModel, ValidationError

from app.api.errors import APIError
from app.providers.base import LLMResult
from app.providers.mlx_local import UnreadableReply

_T = Callable[[], Awaitable[LLMResult[BaseModel]]]


def reply_detail(detail: str, exc: Exception) -> str:
    raw = getattr(exc, "raw", None)
    if isinstance(raw, str) and raw.strip():
        excerpt = raw[:800]
        print(f"unreadable reply: {excerpt}", flush=True)
        return f"{detail} Reply: {excerpt}"
    return detail


async def read_once(generate: _T, detail: str) -> LLMResult[BaseModel]:
    try:
        return await generate()
    except (ValidationError, UnreadableReply):
        try:
            return await generate()
        except (ValidationError, UnreadableReply) as exc:
            raise APIError(502, "AI_UNAVAILABLE", reply_detail(detail, exc)) from exc
