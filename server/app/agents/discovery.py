"""Target-blind creation and private, evidence-based scoring for learning sessions."""

import hashlib
import io
import json
from bisect import bisect_right
from collections.abc import Awaitable
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from PIL import Image
from pydantic import BaseModel

from app.agents.discovery_schemas import Creation, FusedCreation, PhotoCreation, Relevance
from app.api.errors import APIError
from app.api.schemas import Score, TierName
from app.config import LearningScoring, Settings
from app.core.orchestrator import CaptureDraft, PendingCall, _record
from app.providers.base import ImagePart, TextPart
from app.providers.registry import image_for, llm_for
from app.safety.images import reencode_jpeg

PROMPTS = Path(__file__).with_name("prompts")
SCORER_VERSION = "v4"
TIERS: tuple[TierName, ...] = ("N", "R", "SR", "SSR", "UR")


async def tracked[T](settings: Settings, draft: CaptureDraft, role: str, call: Awaitable[T]) -> T:
    temperature = settings.temperatures.get(role, 0.0)
    provider = settings.provider(role)
    version = SCORER_VERSION if role == "assessor" else "v3"
    try:
        result = await call
    except Exception as exc:
        model = settings.model_for(role)
        outcome = "timeout" if isinstance(exc, TimeoutError) else "schema_error"
        draft.calls.append(
            PendingCall(role, provider, model, version, temperature, 0, 0, 0, 0, outcome)
        )
        raise
    _record(
        draft, agent=role, provider=provider, result=result, prompt=version, temperature=temperature
    )
    return result


async def generate[T: BaseModel](
    settings: Settings,
    draft: CaptureDraft,
    role: str,
    prompt: str,
    payload: object,
    image: bytes | None,
    schema: type[T],
) -> T:
    parts: list[TextPart | ImagePart] = [TextPart(text=json.dumps(payload, ensure_ascii=False))]
    if image is not None:
        parts.append(ImagePart(data=image))
    result = await tracked(
        settings,
        draft,
        role,
        llm_for(settings, role).generate_json(
            system=prompt,
            parts=parts,
            schema=schema,
            temperature=settings.temperatures[role],
            seed=1,
            timeout_s=settings.text_timeout_s,
        ),
    )
    return schema.model_validate(result.value)


async def create_photo(
    settings: Settings, draft: CaptureDraft, image: bytes, note: str | None
) -> PhotoCreation:
    prompt = (
        (PROMPTS / "creator_v3.txt").read_text(encoding="utf-8").replace("{{LANGUAGE}}", "English")
    )
    prompt += (
        "\nThis app accepts inanimate objects. Set valid to false when a person, "
        "pet or personal identifier appears in the photo."
    )
    return await generate(
        settings, draft, "curator", prompt, {"learner_note": note}, image, PhotoCreation
    )


async def fuse_items(
    settings: Settings, draft: CaptureDraft, parents: list[dict[str, object]], note: str | None
) -> tuple[FusedCreation, bytes]:
    prompt = (
        (PROMPTS / "fusion_v3.txt").read_text(encoding="utf-8").replace("{{LANGUAGE}}", "English")
    )
    item = await generate(
        settings,
        draft,
        "alchemist",
        prompt,
        {"item_a": parents[0], "item_b": parents[1], "learner_note": note},
        None,
        FusedCreation,
    )
    rendered = await tracked(
        settings,
        draft,
        "image",
        image_for(settings).render(prompt=item.image_prompt, timeout_s=settings.image_timeout_s),
    )
    with Image.open(io.BytesIO(rendered.data)) as picture:
        if picture.width * picture.height > settings.max_megapixels * 1_000_000:
            raise APIError(502, "AI_UNAVAILABLE", "The generated image is too large")
        return item, reencode_jpeg(picture, quality=settings.jpeg_quality)


def scoring_prompt(profile: dict[str, object]) -> str:
    template = (PROMPTS / f"scorer_{SCORER_VERSION}.txt").read_text(encoding="utf-8")
    fields = profile["profile"]
    if not profile["title"] or not isinstance(fields, dict) or not fields:
        raise ValueError("Missing artifact scoring reference")
    values = {
        "ARTIFACT_TITLE": str(profile["title"]),
        "ARTIFACT_REFERENCE": str(profile["reference"]),
        "ARTIFACT_PROFILE_JSON": json.dumps(fields, ensure_ascii=False),
        "ARTIFACT_ANCHOR_ITEMS": json.dumps(profile.get("anchors", []), ensure_ascii=False),
    }
    for key, value in values.items():
        marker = "{{" + key + "}}"
        if template.count(marker) != 1 or not value:
            raise ValueError(f"Missing or ambiguous scoring input {key}")
        template = template.replace(marker, value)
    return template


def score_input(item: Creation, origin: str, note: str | None) -> dict[str, object]:
    return item.model_dump(include={"title", "description", "attributes"}) | {
        "origin": origin,
        "learner_note": note,
    }


def aggregate(result: Relevance, policy: LearningScoring) -> Score:
    facets = result.scores
    total = (
        Decimal(str(policy.conceptual)) * facets.conceptual
        + Decimal(str(policy.cultural)) * facets.cultural
        + Decimal(str(policy.visual)) * facets.visual
    )
    rounded = float(total.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
    return Score(
        **facets.model_dump(), aggregate=rounded, tier=TIERS[bisect_right(policy.cutoffs, rounded)]
    )


def image_hash(image: bytes) -> str:
    return hashlib.sha256(image).hexdigest()
