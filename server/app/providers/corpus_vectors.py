"""Local CPU encoders, with a private Qdrant collection for the resulting vectors."""

import io
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from functools import lru_cache
from time import monotonic
from uuid import NAMESPACE_URL, uuid5

from fastembed import ImageEmbedding, TextEmbedding
from PIL import Image
from qdrant_client import QdrantClient, models
from qdrant_client.http.exceptions import UnexpectedResponse

from app.api.errors import APIError
from app.config import Settings, VectorConfig
from app.core.ids import uuid7
from app.db.models import AICall


@lru_cache(maxsize=4)
def text_encoder(name: str) -> TextEmbedding:
    return TextEmbedding(model_name=name, threads=2)


@lru_cache(maxsize=2)
def image_encoder(name: str) -> ImageEmbedding:
    return ImageEmbedding(model_name=name, threads=2)


def measured[T](model: str, calls: list[AICall], turn: str | None, work: Callable[[], T]) -> T:
    call = AICall(
        id=uuid7(),
        turn_id=turn,
        agent="embedding",
        provider="fastembed",
        model_id=model,
        prompt_version="corpus-v1",
        temperature=0,
        latency_ms=0,
        input_tokens=0,
        output_tokens=0,
        est_cost_usd=0,
        outcome="schema_error",
        created_at=datetime.now(UTC),
    )
    calls.append(call)
    started = monotonic()
    try:
        result = work()
        call.outcome = "ok"
        return result
    finally:
        call.latency_ms = int((monotonic() - started) * 1000)


def point_id(revision: str, section: int | str) -> str:
    return str(uuid5(NAMESPACE_URL, f"mobiclues/{revision}/{section}"))


def connect(settings: Settings) -> QdrantClient:
    if not settings.qdrant_url.startswith("https://") or not settings.qdrant_api_key:
        raise APIError(503, "AI_UNAVAILABLE", "Configure the server's Qdrant Cloud connection")
    return QdrantClient(
        url=settings.qdrant_url, api_key=settings.qdrant_api_key, timeout=settings.vectors.timeout_s
    )


def index_revision(
    client: QdrantClient,
    cfg: VectorConfig,
    track: str,
    revision: str,
    passages: list[str],
    picture: bytes,
    calls: list[AICall],
) -> None:
    if not client.collection_exists(cfg.collection):
        try:
            client.create_collection(
                cfg.collection,
                vectors_config={
                    name: models.VectorParams(size=size, distance=models.Distance.COSINE)
                    for name, size in (
                        ("passage", cfg.text_dimensions),
                        ("image", cfg.visual_dimensions),
                    )
                },
            )
        except UnexpectedResponse as exc:
            if exc.status_code != 409:
                raise
    # Indexed filters are required on managed clusters running strict mode.
    for field in ("track", "revision"):
        client.create_payload_index(
            cfg.collection, field, models.PayloadSchemaType.KEYWORD, wait=True
        )
    texts = measured(
        cfg.text_model,
        calls,
        None,
        lambda: [vector.tolist() for vector in text_encoder(cfg.text_model).embed(passages)],
    )
    with Image.open(io.BytesIO(picture)) as image:
        visual = measured(
            cfg.vision_model,
            calls,
            None,
            lambda: next(
                iter(image_encoder(cfg.vision_model).embed(image.convert("RGB")))
            ).tolist(),
        )
    payload = {"track": track, "revision": revision}
    points = [
        models.PointStruct(id=point_id(revision, i), vector={"passage": v}, payload=payload)
        for i, v in enumerate(texts)
    ]
    points.append(
        models.PointStruct(
            id=point_id(revision, "image"), vector={"image": visual}, payload=payload
        )
    )
    client.upsert(cfg.collection, points, wait=True)


def search(
    client: QdrantClient,
    cfg: VectorConfig,
    track: str,
    revisions: Sequence[str],
    query: str,
    calls: list[AICall],
    turn: str | None,
    *,
    images: bool = False,
) -> list[str]:
    model = cfg.visual_query_model if images else cfg.text_model
    vector = measured(
        model, calls, turn, lambda: next(iter(text_encoder(model).query_embed(query))).tolist()
    )
    results = client.query_points(
        cfg.collection,
        query=vector,
        using="image" if images else "passage",
        query_filter=models.Filter(
            must=[
                models.FieldCondition(key="track", match=models.MatchValue(value=track)),
                models.FieldCondition(key="revision", match=models.MatchAny(any=list(revisions))),
            ]
        ),
        limit=cfg.limit,
        with_payload=False,
    )
    return [str(point.id) for point in results.points]
