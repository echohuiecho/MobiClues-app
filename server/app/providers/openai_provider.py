import base64
import json
import time

import httpx
from pydantic import BaseModel, ValidationError

from app.api.errors import APIError
from app.config import OpenAIChatConfig
from app.providers.base import ImagePart, ImageResult, LLMResult, PlainTextReply, TextPart


class OpenAILLM:
    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        config: OpenAIChatConfig | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.config = config
        self.api_key = api_key
        self.model = model
        self.transport = transport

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
            raise APIError(503, "AI_UNAVAILABLE", "OPENAI_API_KEY is not set")
        content: list[dict[str, object]] = []
        for part in parts:
            if isinstance(part, TextPart):
                content.append({"type": "text", "text": part.text})
            else:
                encoded = base64.b64encode(part.data).decode()
                url = f"data:{part.media_type};base64,{encoded}"
                content.append({"type": "image_url", "image_url": {"url": url}})
        payload: dict[str, object] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": content},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": schema.__name__,
                    "schema": schema.model_json_schema(),
                },
            },
        }
        if schema is PlainTextReply:
            del payload["response_format"]
        if self.config is None or self.config.send_sampling:
            payload["temperature"] = temperature
            if seed is not None:
                payload["seed"] = seed
        started = time.perf_counter()
        async with httpx.AsyncClient(transport=self.transport) as client:
            response = await client.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json=payload,
                timeout=timeout_s,
            )
        if response.status_code >= 400:
            raise APIError(502, "AI_UNAVAILABLE", "OpenAI could not answer")
        body = response.json()
        text = body["choices"][0]["message"]["content"]
        try:
            value = schema.model_validate(
                {"text": text} if schema is PlainTextReply else json.loads(text)
            )
        except (ValidationError, json.JSONDecodeError) as exc:
            raise APIError(502, "AI_UNAVAILABLE", "OpenAI returned an unreadable reply") from exc
        usage = body.get("usage", {})
        inputs = int(usage.get("prompt_tokens", 0))
        outputs = int(usage.get("completion_tokens", 0))
        cost = 0.0
        if self.config is not None:
            cost = (
                inputs * self.config.input_per_million + outputs * self.config.output_per_million
            ) / 1_000_000
        return LLMResult(
            value=value,
            model_id=self.model,
            latency_ms=int((time.perf_counter() - started) * 1000),
            input_tokens=inputs,
            output_tokens=outputs,
            est_cost_usd=cost,
        )


class OpenAIImage:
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
        if not self.api_key:
            raise APIError(503, "AI_UNAVAILABLE", "OPENAI_API_KEY is not set")
        started = time.perf_counter()
        async with httpx.AsyncClient(transport=self.transport) as client:
            response = await client.post(
                "https://api.openai.com/v1/images/generations",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"model": self.model, "prompt": prompt, "size": size},
                timeout=timeout_s,
            )
        if response.status_code >= 400:
            raise APIError(502, "AI_UNAVAILABLE", "OpenAI could not draw")
        encoded = response.json()["data"][0]["b64_json"]
        return ImageResult(
            data=base64.b64decode(encoded),
            model_id=self.model,
            latency_ms=int((time.perf_counter() - started) * 1000),
            est_cost_usd=0.04,
        )
