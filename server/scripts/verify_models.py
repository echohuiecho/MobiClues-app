"""Confirm configured model ids. Skip when no key is available."""

from __future__ import annotations

import httpx
from app.config import Settings, get_settings


def missing_ids(wanted: list[str], listed: set[str]) -> list[str]:
    return [model_id for model_id in wanted if model_id not in listed]


def verify(settings: Settings | None = None) -> str:
    current = settings or get_settings()
    names = {name for name in current.providers.values() if name != "mock"}
    if not names:
        return "skip: the configured providers do not publish a model list"
    notes: list[str] = []
    if "gemini" in names:
        if not current.gemini_api_key:
            notes.append("skip: GEMINI_API_KEY is not set")
        else:
            listed = _gemini_models(current.gemini_api_key)
            wanted = sorted(
                {
                    current.model_for(role)
                    for role in current.providers
                    if current.provider(role) == "gemini"
                }
                | {current.models["gemini_text"], current.models["gemini_image"]}
            )
            absent = missing_ids(wanted, listed)
            if absent:
                raise SystemExit("missing gemini models: " + ", ".join(absent))
            notes.append("gemini ok")
    if "openai" in names:
        if not current.openai_api_key:
            notes.append("skip: OPENAI_API_KEY is not set")
        else:
            listed = _openai_models(current.openai_api_key)
            wanted = sorted(
                {
                    current.model_for(role)
                    for role in current.providers
                    if current.provider(role) == "openai"
                }
                | {current.models["openai_text"], current.models["openai_image"]}
            )
            absent = missing_ids(wanted, listed)
            if absent:
                raise SystemExit("missing openai models: " + ", ".join(absent))
            notes.append("openai ok")
    return "; ".join(notes)


def _gemini_models(api_key: str) -> set[str]:
    response = httpx.get(
        "https://generativelanguage.googleapis.com/v1beta/models",
        params={"key": api_key},
        timeout=20,
    )
    response.raise_for_status()
    return {item["name"].removeprefix("models/") for item in response.json().get("models", [])}


def _openai_models(api_key: str) -> set[str]:
    response = httpx.get(
        "https://api.openai.com/v1/models",
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=20,
    )
    response.raise_for_status()
    return {item["id"] for item in response.json().get("data", [])}


def main() -> None:
    print(verify())


if __name__ == "__main__":
    main()
