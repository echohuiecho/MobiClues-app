from pathlib import Path

from app.config import load_settings
from app.providers.gemini import GeminiImage
from app.providers.mock import MockImageGen
from app.providers.openai_provider import OpenAIImage
from app.providers.registry import image_for


def test_image_provider_follows_config() -> None:
    settings = load_settings()
    assert isinstance(image_for(settings), MockImageGen)
    gemini = settings.model_copy(update={"providers": {**settings.providers, "image": "gemini"}})
    openai = settings.model_copy(update={"providers": {**settings.providers, "image": "openai"}})
    assert isinstance(image_for(gemini), GeminiImage)
    assert isinstance(image_for(openai), OpenAIImage)


def test_only_fusion_asks_for_an_image() -> None:
    root = Path(__file__).resolve().parents[1] / "app" / "core"
    fusion = (root / "fusion.py").read_text(encoding="utf-8")
    capture = (root / "orchestrator.py").read_text(encoding="utf-8")
    chat = (root.parents[0] / "api" / "messages.py").read_text(encoding="utf-8")
    assert "image_for(" in fusion
    assert "MockImageGen(" not in fusion
    assert "image_for(" not in capture
    assert "image_for(" not in chat


def test_the_removed_local_provider_is_refused() -> None:
    """MLX (Qwen and Flux) was removed; an old config that still says "mlx" fails clearly."""
    import pytest
    from app.api.errors import APIError
    from app.providers.registry import llm_for

    settings = load_settings()
    local = settings.model_copy(
        update={"providers": {**settings.providers, "image": "mlx", "curator": "mlx"}}
    )
    with pytest.raises(APIError):
        image_for(local)
    with pytest.raises(APIError):
        llm_for(local, "curator")
