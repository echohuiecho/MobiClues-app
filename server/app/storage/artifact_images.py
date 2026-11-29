import re
from pathlib import Path

from app.config import SERVER_ROOT

_ID = re.compile(r"[A-Za-z0-9-]+")


def safe_artifact_id(artifact_id: str) -> str | None:
    if _ID.fullmatch(artifact_id) is None:
        return None
    return artifact_id


def artifact_image_file(blob_dir: Path, artifact_id: str) -> Path:
    return blob_dir / "artifacts" / f"{artifact_id}.jpg"


def find_artifact_image(blob_dir: Path, artifact_id: str) -> Path | None:
    """A picture saved for this artifact wins over the original corpus file."""
    if safe_artifact_id(artifact_id) is None:
        return None
    stored = artifact_image_file(blob_dir, artifact_id)
    if stored.is_file():
        return stored
    corpus = SERVER_ROOT / "corpus" / "images" / f"{artifact_id}.jpg"
    if corpus.is_file():
        return corpus
    return None
