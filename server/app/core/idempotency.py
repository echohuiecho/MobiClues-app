from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.errors import APIError
from app.core.ids import uuid7
from app.db.models import Turn


def request_hash(payload: object) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def claim_turn(
    db: Session,
    *,
    user_id: str,
    session_id: str | None,
    key: str,
    kind: str,
    digest: str,
) -> tuple[Turn, dict[str, Any] | None]:
    """Reserve a turn. A stored envelope means the caller should replay it."""
    existing = db.scalar(select(Turn).where(Turn.user_id == user_id, Turn.idempotency_key == key))
    if existing is not None:
        if existing.request_hash != digest:
            raise APIError(
                422,
                "IDEMPOTENCY_KEY_REUSED",
                "That key was already used",
                detail="Send a new idempotency key when the request changes.",
            )
        if existing.status == "pending":
            raise APIError(
                409,
                "IDEMPOTENCY_IN_PROGRESS",
                "That turn is still running",
                retryable=True,
            )
        stored = existing.status in {"completed", "rejected"}
        if stored and isinstance(existing.response_json, dict):
            return existing, existing.response_json
        existing.status = "pending"
        existing.error_code = None
        existing.response_json = None
        existing.completed_at = None
        db.commit()
        return existing, None
    turn = Turn(
        id=uuid7(),
        session_id=session_id,
        user_id=user_id,
        idempotency_key=key,
        kind=kind,
        status="pending",
        request_hash=digest,
        response_json=None,
        error_code=None,
        timings_ms=None,
        created_at=datetime.now(UTC),
        completed_at=None,
    )
    db.add(turn)
    db.commit()
    db.refresh(turn)
    return turn, None


def finish_turn(
    db: Session,
    turn: Turn,
    *,
    status: str,
    body: dict[str, Any],
    http_status: int,
) -> None:
    turn.status = status
    turn.response_json = {"http_status": http_status, "body": body}
    turn.completed_at = datetime.now(UTC)
    db.commit()


def fail_turn(db: Session, turn: Turn, code: str, detail: str | None = None) -> None:
    turn.status = "failed"
    turn.error_code = code
    if detail:
        turn.response_json = {
            "http_status": 502 if code == "AI_UNAVAILABLE" else 400,
            "body": {"code": code, "detail": detail[:1200]},
        }
    turn.completed_at = datetime.now(UTC)
    db.commit()


def fail_stale_pending(db: Session, *, minutes: int = 5) -> int:
    cutoff = datetime.now(UTC) - timedelta(minutes=minutes)
    rows = db.scalars(select(Turn).where(Turn.status == "pending")).all()
    changed = 0
    for row in rows:
        created = row.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=UTC)
        if created < cutoff:
            row.status = "failed"
            row.error_code = "AI_TIMEOUT"
            changed += 1
    if changed:
        db.commit()
    return changed
