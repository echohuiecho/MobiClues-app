import pytest
from app.agents.curator import describe_image
from app.agents.schemas import ItemDescription
from app.providers.base import ImagePart, LLMResult, TextPart
from app.providers.mock import MockLLM
from pydantic import BaseModel, ValidationError


class _Flaky:
    def __init__(self) -> None:
        self.calls = 0
        self.repair = ""

    async def generate_json(
        self,
        *,
        system: str,
        parts: list[TextPart | ImagePart],
        schema: type[BaseModel],
        temperature: float,
        seed: int | None,
        timeout_s: float,
    ) -> LLMResult[BaseModel]:
        del system, schema, temperature, seed, timeout_s
        self.calls += 1
        self.repair = " ".join(part.text for part in parts if isinstance(part, TextPart))
        if self.calls == 1:
            raise ValidationError.from_exception_data("ItemDescription", [])
        return await MockLLM().generate_json(
            system="x",
            parts=[ImagePart(data=b"mug")],
            schema=ItemDescription,
            temperature=0,
            seed=1,
            timeout_s=1,
        )


@pytest.mark.asyncio
async def test_a_schema_failure_is_retried_once() -> None:
    flaky = _Flaky()
    result = await describe_image(flaky, b"mug", temperature=0.2, timeout_s=30)
    assert flaky.calls == 2
    assert "markings and visible_text to empty arrays" in flaky.repair
    assert "at most four short objects" in flaky.repair
    assert isinstance(result.value, ItemDescription)
