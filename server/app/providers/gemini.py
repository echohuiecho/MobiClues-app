import base64
import json
import time

import httpx
from pydantic import BaseModel, ValidationError

from app.api.errors import APIError
from app.providers.base import ImagePart, ImageResult, LLMResult, PlainTextReply, TextPart


class GeminiLLM:
    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        input_per_million: float = 0.3,
        output_per_million: float = 2.5,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.transport = transport
        self.input_per_million = input_per_million
        self.output_per_million = output_per_million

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
        if not self.api_key:
            raise APIError(503, "AI_UNAVAILABLE", "GEMINI_API_KEY is not set")
        generation: dict[str, object] = {
            "temperature": temperature,
            "responseMimeType": "application/json",
            "responseJsonSchema": schema.model_json_schema(),
        }
        if schema is PlainTextReply:
            del generation["responseJsonSchema"], generation["responseMimeType"]
        if seed is not None:
            generation["seed"] = seed
        payload = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [_part(part) for part in parts]}],
            "generationConfig": generation,
        }
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        )
        started = time.perf_counter()
        async with httpx.AsyncClient(transport=self.transport) as client:
            response = await client.post(
                url,
                params={"key": self.api_key},
                json=payload,
                timeout=timeout_s,
            )
        if response.status_code >= 400:
            raise APIError(502, "AI_UNAVAILABLE", "Gemini could not answer")
        body = response.json()
        text = body["candidates"][0]["content"]["parts"][0]["text"]
        try:
            value = schema.model_validate(
                {"text": text} if schema is PlainTextReply else json.loads(text)
            )
        except (ValidationError, json.JSONDecodeError) as exc:
            raise APIError(502, "AI_UNAVAILABLE", "Gemini returned an unreadable reply") from exc
        usage = body.get("usageMetadata", {})
        input_tokens = int(usage.get("promptTokenCount", 0))
        output_tokens = int(usage.get("candidatesTokenCount", 0))
        cost = (
            input_tokens * self.input_per_million + output_tokens * self.output_per_million
        ) / 1_000_000
        return LLMResult(
            value=value,
            model_id=self.model,
            latency_ms=int((time.perf_counter() - started) * 1000),
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            est_cost_usd=cost,
        )


def _part(part: TextPart | ImagePart) -> dict[str, object]:
    if isinstance(part, TextPart):
        return {"text": part.text}
    encoded = base64.b64encode(part.data).decode()
    return {"inlineData": {"mimeType": part.media_type, "data": encoded}}


class GeminiImage:
    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.transport = transport

    async def render(
        self,
        *,
        prompt: str,
        size: str = "1024x1024",
        timeout_s: float,
    ) -> ImageResult:
        del size
        if not self.api_key:
            raise APIError(503, "AI_UNAVAILABLE", "GEMINI_API_KEY is not set")
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        )
        started = time.perf_counter()
        async with httpx.AsyncClient(transport=self.transport) as client:
            response = await client.post(
                url,
                params={"key": self.api_key},
                json={"contents": [{"role": "user", "parts": [{"text": prompt}]}]},
                timeout=timeout_s,
            )
        if response.status_code >= 400:
            raise APIError(502, "AI_UNAVAILABLE", "Gemini could not draw")
        data = response.json()["candidates"][0]["content"]["parts"][0]["inlineData"]["data"]
        return ImageResult(
            data=base64.b64decode(data),
            model_id=self.model,
            latency_ms=int((time.perf_counter() - started) * 1000),
            est_cost_usd=0.04,
        )
