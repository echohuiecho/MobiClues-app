"""Artifact pictures. An admin-saved picture in the blob store wins over the corpus file."""

import re
from pathlib import Path

from app.config import SERVER_ROOT
from app.storage.store import BlobStore

_ID = re.compile(r"[A-Za-z0-9-]+")
CORPUS_IMAGES = SERVER_ROOT / "corpus" / "images"


def safe_artifact_id(artifact_id: str) -> str | None:
    if _ID.fullmatch(artifact_id) is None:
        return None
    return artifact_id


def artifact_key(artifact_id: str) -> str:
    return f"artifacts/{artifact_id}.jpg"


def corpus_image(artifact_id: str) -> Path | None:
    if safe_artifact_id(artifact_id) is None:
        return None
    path = CORPUS_IMAGES / f"{artifact_id}.jpg"
    return path if path.is_file() else None


def save_artifact_image(store: BlobStore, artifact_id: str, jpeg: bytes) -> None:
    if safe_artifact_id(artifact_id) is None:
        raise ValueError("invalid artifact id")
    store.put(artifact_key(artifact_id), jpeg)


def delete_artifact_image(store: BlobStore, artifact_id: str) -> None:
    if safe_artifact_id(artifact_id) is not None:
        store.delete(artifact_key(artifact_id))


def has_artifact_image(store: BlobStore, artifact_id: str) -> bool:
    if safe_artifact_id(artifact_id) is None:
        return False
    return store.exists(artifact_key(artifact_id)) or corpus_image(artifact_id) is not None


def load_artifact_image(store: BlobStore, artifact_id: str) -> bytes | None:
    if safe_artifact_id(artifact_id) is None:
        return None
    saved = store.get(artifact_key(artifact_id))
    if saved is not None:
        return saved
    corpus = corpus_image(artifact_id)
    return corpus.read_bytes() if corpus is not None else None
