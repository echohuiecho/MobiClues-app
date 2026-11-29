import hashlib
import os
import time
from pathlib import Path


def blob_path(root: Path, sha256: str) -> Path:
    return root / sha256[:2] / sha256[2:4] / f"{sha256}.jpg"


def write_blob(root: Path, data: bytes) -> str:
    sha256 = hashlib.sha256(data).hexdigest()
    path = blob_path(root, sha256)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_bytes(data)
    return sha256


def read_blob(root: Path, sha256: str) -> bytes:
    return blob_path(root, sha256).read_bytes()


def purge_orphans(root: Path, referenced: set[str], *, older_than_s: int = 3600) -> int:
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
