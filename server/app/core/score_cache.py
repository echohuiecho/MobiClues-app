from typing import Any

from sqlalchemy.orm import Session

from app.db.models import ScoreCache


def lookup_score(
    db: Session,
    *,
    image_sha256: str,
    artifact_id: str,
    prompt_version: str,
    model_id: str,
) -> dict[str, Any] | None:
    row = db.get(ScoreCache, (image_sha256, artifact_id, prompt_version, model_id))
    if row is None or not isinstance(row.result_json, dict):
        return None
    return row.result_json


def store_score(
    db: Session,
    *,
    image_sha256: str,
    artifact_id: str,
    prompt_version: str,
    model_id: str,
    result: dict[str, Any],
) -> None:
    db.merge(
        ScoreCache(
            image_sha256=image_sha256,
            artifact_id=artifact_id,
            prompt_version=prompt_version,
            model_id=model_id,
            result_json=result,
        )
    )
    db.commit()
