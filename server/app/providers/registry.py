from app.api.errors import APIError
from app.config import Settings
from app.providers.base import LLM, ImageGen
from app.providers.gemini import GeminiImage, GeminiLLM
from app.providers.mlx_local import MLXLLM, MLXImage
from app.providers.mock import MockImageGen, MockLLM
from app.providers.openai_provider import OpenAIImage, OpenAILLM


def llm_for(settings: Settings, role: str) -> LLM:
    name = settings.provider(role)
    if name == "mock":
        return MockLLM()
    if name == "mlx":
        return MLXLLM(settings.models["mlx_text"])
    if name == "openai":
        return OpenAILLM(settings.openai_api_key, settings.models["openai_text"])
    if name == "gemini":
        return GeminiLLM(
            settings.gemini_api_key,
            settings.models["gemini_text"],
            input_per_million=settings.input_per_million,
            output_per_million=settings.output_per_million,
        )
    raise APIError(503, "AI_UNAVAILABLE", "That model provider is not configured")


def image_for(settings: Settings) -> ImageGen:
    name = settings.provider("image")
    if name == "mock":
        return MockImageGen()
    if name == "gemini":
        return GeminiImage(settings.gemini_api_key, settings.models["gemini_image"])
    if name == "openai":
        return OpenAIImage(settings.openai_api_key, settings.models["openai_image"])
    if name == "mlx":
        return MLXImage(settings.models["mlx_image"])
    raise APIError(503, "AI_UNAVAILABLE", "That image provider is not configured")
