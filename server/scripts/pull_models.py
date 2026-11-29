"""Download the local vision and fusion weights named in config.

This writes files into the Hugging Face cache. It does not import MLX and it
does not load either model.
"""

from __future__ import annotations

import ast
import importlib.util
from collections.abc import Callable
from pathlib import Path

from app.config import get_settings


def planned_repos(
    vision: str,
    image_alias: str,
    flux_repo: str,
    encoder_repos: list[str],
) -> list[str]:
    """Vision repo, the FLUX repo, and the small encoder when the alias is 4B."""
    repos = [vision, flux_repo]
    if "4b" in image_alias:
        repos.extend(encoder_repos)
    unique: list[str] = []
    for repo in repos:
        if repo not in unique:
            unique.append(repo)
    return unique


def model_name_from_source(source: str, alias: str) -> str:
    found: dict[str, str] = {}
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Dict):
            continue
        for key, value in zip(node.keys, node.values, strict=False):
            if not isinstance(key, ast.Constant) or not isinstance(key.value, str):
                continue
            if not isinstance(value, ast.Call):
                continue
            for keyword in value.keywords:
                if keyword.arg != "model_name" or not isinstance(keyword.value, ast.Constant):
                    continue
                if isinstance(keyword.value.value, str):
                    found[key.value] = keyword.value.value
    if alias in found:
        return found[alias]
    if "flux2-klein-4b" in found:
        return found["flux2-klein-4b"]
    raise SystemExit(f"mflux has no model named {alias}")


def class_constant(source: str, class_name: str, name: str) -> str:
    for node in ast.parse(source).body:
        if not isinstance(node, ast.ClassDef) or node.name != class_name:
            continue
        for statement in node.body:
            if not isinstance(statement, ast.Assign):
                continue
            for target in statement.targets:
                if (
                    isinstance(target, ast.Name)
                    and target.id == name
                    and isinstance(statement.value, ast.Constant)
                    and isinstance(statement.value.value, str)
                ):
                    return statement.value.value
    raise SystemExit(f"mflux is missing {class_name}.{name}")


def module_constant(source: str, name: str) -> str:
    for node in ast.parse(source).body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if (
                isinstance(target, ast.Name)
                and target.id == name
                and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)
            ):
                return node.value.value
    raise SystemExit(f"mflux is missing {name}")


def mflux_root() -> Path:
    spec = importlib.util.find_spec("mflux")
    if spec is None or spec.origin is None:
        raise SystemExit("The local extra is not installed. Run: uv sync --extra local")
    return Path(spec.origin).parent


def image_sources(alias: str) -> tuple[str, list[str]]:
    root = mflux_root()
    config = (root / "models/common/config/model_config.py").read_text(encoding="utf-8")
    weights = (root / "models/flux2/weights/flux2_weight_definition.py").read_text(encoding="utf-8")
    encoder = (root / "models/flux2/model/flux2_text_encoder/small_text_encoder.py").read_text(
        encoding="utf-8"
    )
    flux_repo = model_name_from_source(config, alias)
    small = class_constant(weights, "Qwen3SmallTextEncoderWeightDefinition", "REPO")
    adapter = module_constant(encoder, "ADAPTER_REPO")
    return flux_repo, [small, adapter]


def pull(repos: list[str], fetch: Callable[[str], None]) -> None:
    for repo in repos:
        print(f"downloading {repo}", flush=True)
        try:
            fetch(repo)
        except Exception as exc:
            raise SystemExit(f"{repo}: {exc}") from exc
        print(f"ready {repo}", flush=True)


def main() -> None:
    settings = get_settings()
    vision = settings.models["mlx_text"]
    alias = settings.models["mlx_image"]
    flux_repo, encoder_repos = image_sources(alias)
    repos = planned_repos(vision, alias, flux_repo, encoder_repos)
    try:
        from huggingface_hub import snapshot_download
    except ImportError as exc:
        raise SystemExit("The local extra is not installed. Run: uv sync --extra local") from exc
    pull(repos, lambda repo: snapshot_download(repo_id=repo))


if __name__ == "__main__":
    main()
