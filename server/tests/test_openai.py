import json

import httpx
import pytest
from app.agents.schemas import ItemDescription
from app.providers.base import TextPart
from app.providers.openai_provider import OpenAILLM

_DESCRIPTION = (
    "A thick ceramic mug with a sturdy handle and a plain matte glaze, "
    "photographed on a wooden table in ordinary daylight with no writing."
)


@pytest.mark.asyncio
async def test_openai_json_comes_from_the_chat_response() -> None:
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

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer test-key"
        body = {
            "choices": [{"message": {"content": json.dumps(item)}}],
            "usage": {"prompt_tokens": 4, "completion_tokens": 8},
        }
        return httpx.Response(200, json=body)

    provider = OpenAILLM("test-key", "gpt-4.1", transport=httpx.MockTransport(handler))
    result = await provider.generate_json(
        system="describe",
        parts=[TextPart(text="photo")],
        schema=ItemDescription,
        temperature=0.2,
        seed=None,
        timeout_s=30,
    )
    assert isinstance(result.value, ItemDescription)
    assert result.model_id == "gpt-4.1"
