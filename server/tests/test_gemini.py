import json

import httpx
import pytest
from app.agents.schemas import ItemDescription
from app.providers.base import TextPart
from app.providers.gemini import GeminiLLM

_DESCRIPTION = (
    "A thick ceramic mug with a sturdy handle and a plain matte glaze, "
    "photographed on a wooden table in ordinary daylight with no writing."
)


def _transport(payload: dict[str, object]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["key"] == "test-key"
        assert b"gemini-3.5-flash" in request.url.raw_path
        return httpx.Response(200, json=payload)

    return httpx.MockTransport(handler)


@pytest.mark.asyncio
async def test_gemini_json_is_parsed_from_the_http_body() -> None:
    item = {
        "subject_type": "object",
        "contains_person": False,
        "unsafe": False,
        "title": "Ceramic Tea Mug",
        "materials": ["ceramic"],
        "markings": [],
        "visible_text": [],
        "visual_features": ["handle"],
        "likely_function": "holding a drink",
        "description": _DESCRIPTION,
    }
    body = {
        "candidates": [{"content": {"parts": [{"text": json.dumps(item)}]}}],
        "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 20},
    }
    provider = GeminiLLM("test-key", "gemini-3.5-flash", transport=_transport(body))
    result = await provider.generate_json(
        system="describe",
        parts=[TextPart(text="photo")],
        schema=ItemDescription,
        temperature=0.2,
        seed=1,
        timeout_s=30,
    )
    assert isinstance(result.value, ItemDescription)
    assert result.value.title == "Ceramic Tea Mug"
    assert result.model_id == "gemini-3.5-flash"
    assert result.input_tokens == 10
