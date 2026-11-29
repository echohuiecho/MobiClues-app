import sys

import pytest
from app.config import load_settings
from scripts.pull_models import model_name_from_source, planned_repos, pull

_CONFIG = """
MODELS = {
    "flux2-klein-4b": ModelConfig(
        priority=11,
        aliases=["flux2-klein-4b"],
        model_name="black-forest-labs/FLUX.2-klein-4B",
    ),
}
"""


def test_the_plan_includes_the_configured_repos() -> None:
    settings = load_settings()
    repos = planned_repos(
        settings.models["mlx_text"],
        settings.models["mlx_image"],
        "black-forest-labs/FLUX.2-klein-4B",
        ["Qwen/Qwen3-0.6B", "AiArtLab/qwen3-0.6b-4b-adapter"],
    )
    assert repos[0] == settings.models["mlx_text"]
    assert "black-forest-labs/FLUX.2-klein-4B" in repos
    assert "4b" in settings.models["mlx_image"]
    assert repos[-2:] == ["Qwen/Qwen3-0.6B", "AiArtLab/qwen3-0.6b-4b-adapter"]


def test_a_larger_flux_alias_skips_the_small_encoder() -> None:
    settings = load_settings()
    repos = planned_repos(
        settings.models["mlx_text"],
        "flux-schnell",
        "black-forest-labs/FLUX.1-schnell",
        ["Qwen/Qwen3-0.6B", "AiArtLab/qwen3-0.6b-4b-adapter"],
    )
    assert repos == [settings.models["mlx_text"], "black-forest-labs/FLUX.1-schnell"]


def test_the_alias_is_read_from_mflux_source() -> None:
    assert model_name_from_source(_CONFIG, "flux2-klein-4b") == "black-forest-labs/FLUX.2-klein-4B"
    assert model_name_from_source(_CONFIG, "missing") == "black-forest-labs/FLUX.2-klein-4B"


def test_a_fake_downloader_is_called_and_mlx_stays_unimported() -> None:
    fetched: list[str] = []
    pull(["org/vision", "org/flux"], fetched.append)
    assert fetched == ["org/vision", "org/flux"]
    assert "mlx.core" not in sys.modules
    assert "mflux" not in sys.modules


def test_a_failed_download_exits() -> None:
    def fetch(_repo: str) -> None:
        raise OSError("offline")

    with pytest.raises(SystemExit, match="offline"):
        pull(["org/vision"], fetch)
