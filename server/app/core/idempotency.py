from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.api.errors import APIError
from app.core.ids import uuid7
from app.db.models import Session as LearningSession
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
    assigns_session: bool = False,
) -> tuple[Turn, dict[str, Any] | None]:
    """Reserve a turn. A stored envelope means the caller should replay it."""
    existing = db.scalar(select(Turn).where(Turn.user_id == user_id, Turn.idempotency_key == key))
    if existing is not None:
        if (
            existing.session_id
            and db.scalar(
                select(LearningSession.deleted_at).where(LearningSession.id == existing.session_id)
            )
            is not None
        ):
            raise APIError(404, "VALIDATION_ERROR", "That session was not found")
        if (
            existing.request_hash != digest
            or existing.kind != kind
            or (not assigns_session and existing.session_id != session_id)
        ):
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
        # A retry may race another retry of the same failed turn. Only one owns the work.
        retry = (
            update(Turn)
            .where(Turn.id == existing.id, Turn.status == existing.status)
            .values(
                status="pending",
                error_code=None,
                response_json=None,
                completed_at=None,
                created_at=datetime.now(UTC),
            )
        )
        try:
            claimed = db.connection().execute(retry).rowcount == 1
            db.commit()
        except DBAPIError as exc:
            db.rollback()
            if getattr(exc.orig, "code", None) != "MC409":
                raise
            claimed = False
        if not claimed:
            return claim_turn(
                db,
                user_id=user_id,
                session_id=session_id,
                key=key,
                kind=kind,
                digest=digest,
                assigns_session=assigns_session,
            )
        db.refresh(existing)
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
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        winner = db.scalar(
            select(Turn.id).where(Turn.user_id == user_id, Turn.idempotency_key == key)
        )
        if winner is None:
            raise
        return claim_turn(
            db,
            user_id=user_id,
            session_id=session_id,
            key=key,
            kind=kind,
            digest=digest,
            assigns_session=assigns_session,
        )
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
