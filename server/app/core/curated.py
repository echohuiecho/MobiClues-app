"""Publish immutable, citable readings and pin track membership for a study session."""

import hashlib
from collections.abc import Callable
from contextlib import closing
from importlib.metadata import version
from itertools import zip_longest
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.api.errors import APIError
from app.config import Settings, VectorConfig
from app.core.budget import ensure_budget
from app.core.idempotency import request_hash
from app.core.pedagogy import guide_for
from app.db.models import AICall, Artifact, CorpusPublication, CorpusRevision, SessionCorpus
from app.db.supabase_rpc import StaleWriteError
from app.providers import corpus_vectors as vectors
from app.storage.artifact_images import load_artifact_image, save_artifact_image
from app.storage.store import get_blob_store


def sections(text: str) -> list[str]:
    """Keep paragraph order and repeat section headings on each citable excerpt."""
    heading = ""
    passages: list[str] = []
    paragraph = ""
    for raw in [*text.splitlines(), ""]:
        line = raw.strip()
        if not line or line == "---" or line.startswith("#") or line.startswith("* "):
            if paragraph:
                passages.append(f"{heading} — {paragraph}" if heading else paragraph)
                paragraph = ""
        if line.startswith("#"):
            heading = line.lstrip("# ").strip()
        elif line and line != "---":
            paragraph = " ".join((paragraph, line.lstrip("* ").replace("**", ""))).strip()
    result: list[str] = []
    for passage in passages:
        words = passage.split()
        result.extend(" ".join(words[i : i + 100]) for i in range(0, len(words), 100))
    return result


def document(row: Artifact) -> dict[str, Any]:
    fields = {
        field: getattr(row, field)
        for field in (
            "name_en",
            "name_zh_hant",
            "theme",
            "aliases",
            "profile",
            "clue_ladder",
            "reveal",
            "sources",
        )
    }
    fields["reveal"] = {**row.reveal, "pedagogy": guide_for(row).model_dump()}
    return fields


def published(db: Session, track: str | None = None) -> list[CorpusRevision]:
    query = select(CorpusRevision).join(
        CorpusPublication, CorpusPublication.revision_id == CorpusRevision.id
    )
    if track:
        query = query.where(CorpusRevision.track == track)
    return list(db.scalars(query.order_by(CorpusRevision.artifact_id)))


def target(revision: CorpusRevision) -> Artifact:
    # Detached value so a draft edit cannot change a running session.
    return Artifact(id=revision.artifact_id, **revision.document, corpus_version=revision.id)


def assigned(db: Session, session_id: str, fallback: Artifact) -> Artifact:
    pin = db.get(SessionCorpus, session_id)
    return target(db.get_one(CorpusRevision, pin.target_revision)) if pin else fallback


def readings(rows: list[CorpusRevision]) -> dict[str, str]:
    out = {}
    for row in rows:
        citation = row.document["sources"][0]["title"]
        for i, passage in enumerate(sections(row.document["reveal"]["reading_text"])):
            out[vectors.point_id(row.id, i)] = f"{passage} [{citation}, passage {i + 1}]"
    return out


def embed_config(row: CorpusRevision) -> VectorConfig:
    return VectorConfig.model_validate(row.embeddings)


def publish(db: Session, row: Artifact, settings: Settings) -> CorpusRevision:
    data, artifact_id = document(row), row.id
    if not row.sources or not sections(row.reveal.get("reading_text", "")):
        raise APIError(422, "VALIDATION_ERROR", "Add a cited reading before indexing this artifact")
    previous = db.get(CorpusPublication, artifact_id)
    before = previous.revision_id if previous else None
    db.rollback()
    picture = load_artifact_image(get_blob_store(), artifact_id)
    if picture is None:
        raise APIError(422, "VALIDATION_ERROR", "Add the reveal image before indexing")
    content_hash = hashlib.sha256(picture).hexdigest()
    config = settings.vectors.model_dump() | {"encoder_version": version("fastembed")}
    revision = request_hash([artifact_id, data, content_hash, config])
    existing = db.get(CorpusRevision, revision)
    if before == revision and existing:
        return existing
    ensure_budget(db, settings)
    indexed = existing is not None
    db.rollback()
    calls: list[AICall] = []
    try:
        if not indexed:
            with closing(vectors.connect(settings)) as client:
                vectors.index_revision(
                    client,
                    settings.vectors,
                    data["theme"],
                    revision,
                    sections(data["reveal"]["reading_text"]),
                    picture,
                    calls,
                )
            save_artifact_image(get_blob_store(), revision, picture)
        current = db.get_one(Artifact, artifact_id)
        publication = db.get(CorpusPublication, artifact_id)
        current_id = publication.revision_id if publication else None
        if document(current) != data or current_id not in (before, revision):
            raise APIError(409, "VERSION_CONFLICT", "The draft changed during indexing")
        saved = db.get(CorpusRevision, revision)
        if saved is None:
            saved = CorpusRevision(
                id=revision,
                artifact_id=artifact_id,
                track=data["theme"],
                document=data,
                embeddings=config,
            )
            db.add(saved)
            db.flush()
        if publication is None:
            db.add(CorpusPublication(artifact_id=artifact_id, revision_id=revision))
        else:
            publication.revision_id = revision
        current.status = "published"
        db.add_all(calls)
        db.commit()
        return saved
    except Exception as exc:
        db.rollback()
        db.add_all(calls)
        db.commit()
        if isinstance(exc, APIError):
            raise
        if isinstance(exc, (IntegrityError, StaleDataError)) or (
            isinstance(exc, DBAPIError) and isinstance(exc.orig, StaleWriteError)
        ):
            raise APIError(
                409, "VERSION_CONFLICT", "Publication changed. Retry the saved draft"
            ) from exc
        raise APIError(
            503, "AI_UNAVAILABLE", "Corpus indexing is unavailable", retryable=True
        ) from exc


def retriever(
    settings: Settings, rows: list[CorpusRevision], *, images: bool = False
) -> Callable[[str, list[AICall], str | None], list[str]]:
    track = rows[0].track
    groups: dict[str, tuple[VectorConfig, list[str]]] = {}
    for row in rows:
        cfg = embed_config(row)
        groups.setdefault(request_hash(row.embeddings), (cfg, []))[1].append(row.id)

    def retrieve(query: str, calls: list[AICall], turn: str | None) -> list[str]:
        with closing(vectors.connect(settings)) as client:
            matches = [
                vectors.search(client, cfg, track, ids, query, calls, turn, images=images)
                for cfg, ids in groups.values()
            ]
        return [item for batch in zip_longest(*matches) for item in batch if item][
            : settings.vectors.limit
        ]

    return retrieve
