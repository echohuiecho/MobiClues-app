"""Artifact pictures, kept in the blob store as `artifacts/{id}.jpg`."""

import re

from app.storage.store import BlobStore

_ID = re.compile(r"[A-Za-z0-9-]+")


def safe_artifact_id(artifact_id: str) -> str | None:
    if _ID.fullmatch(artifact_id) is None:
        return None
    return artifact_id


def artifact_key(artifact_id: str) -> str:
    return f"artifacts/{artifact_id}.jpg"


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
    return store.exists(artifact_key(artifact_id))


def load_artifact_image(store: BlobStore, artifact_id: str) -> bytes | None:
    if safe_artifact_id(artifact_id) is None:
        return None
    return store.get(artifact_key(artifact_id))
