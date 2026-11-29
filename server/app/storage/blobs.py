"""Content-addressed photos and fusion pictures. The key is the SHA-256 of the JPEG."""

import hashlib
import os
import time
from pathlib import Path

from app.storage.store import BlobStore, LocalBlobStore


def blob_key(sha256: str) -> str:
    return f"{sha256[:2]}/{sha256[2:4]}/{sha256}.jpg"


def blob_path(root: Path, sha256: str) -> Path:
    return root / blob_key(sha256)


def put_blob(store: BlobStore, data: bytes) -> str:
    """Store a JPEG once and return its SHA-256. Writing the same bytes again is a no-op."""
    sha256 = hashlib.sha256(data).hexdigest()
    key = blob_key(sha256)
    if not store.exists(key):
        store.put(key, data)
    return sha256


def get_blob(store: BlobStore, sha256: str) -> bytes | None:
    return store.get(blob_key(sha256))


def write_blob(root: Path, data: bytes) -> str:
    """Local-folder shortcut for scripts and tests."""
    return put_blob(LocalBlobStore(root), data)


def read_blob(root: Path, sha256: str) -> bytes:
    """Local-folder shortcut for scripts and tests."""
    return blob_path(root, sha256).read_bytes()


def purge_orphans(root: Path, referenced: set[str], *, older_than_s: int = 3600) -> int:
    """Delete unreferenced local blobs. Supabase buckets are cleaned from the dashboard."""
    if not root.exists():
        return 0
    removed = 0
    cutoff = time.time() - older_than_s
    for path in root.glob("*/*/*.jpg"):
        sha256 = path.stem
        if sha256 in referenced:
            continue
        if path.stat().st_mtime > cutoff:
            continue
        path.unlink()
        removed += 1
    return removed


def age_file(path: Path, *, seconds: int) -> None:
    stamp = time.time() - seconds
    os.utime(path, (stamp, stamp))
