import random
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Response
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_user
from app.api.errors import PROBLEM_RESPONSES, APIError
from app.api.schemas import Clue, Difficulty, Reveal, SessionStart
from app.api.schemas import Session as SessionBody
from app.config import get_settings
from app.core.idempotency import claim_turn, fail_turn, finish_turn, request_hash
from app.core.ids import uuid7
from app.core.reveal import build_reveal
from app.db.models import Artifact, Turn, User
from app.db.models import Session as SessionRow
from app.observability import request_id_var
from app.storage.artifact_images import load_artifact_image
from app.storage.store import get_blob_store

router = APIRouter(responses=PROBLEM_RESPONSES)


def current_clue(db: Session, row: SessionRow) -> Clue | None:
    """The clue for the round that is about to be played."""
    artifact = db.get(Artifact, row.artifact_id)
    ladder = artifact.clue_ladder if artifact is not None else None
    if not isinstance(ladder, list) or not ladder:
        return None
    level = row.clue_level or 1
    index = max(0, min(len(ladder), level) - 1)
    return Clue(level=level, dimension="conceptual", text=str(ladder[index]))


def _difficulty(db: Session | None, row: SessionRow) -> Difficulty | None:
    if db is None:
        return None
    artifact = db.get(Artifact, row.artifact_id)
    if artifact is None:
        return None
    return "easy" if artifact.difficulty == "easy" else "hard"


def public_session(row: SessionRow, db: Session | None = None) -> SessionBody:
    return SessionBody(
        id=row.id,
        status=row.status,  # type: ignore[arg-type]
        round_no=row.round_no,
        max_rounds=row.max_rounds,
        clue_level=row.clue_level,
        best_aggregate=row.best_aggregate,
        version=row.version,
        theme=row.theme,
        current_clue=current_clue(db, row) if db is not None else None,
        difficulty=_difficulty(db, row),
    )


def pick_artifact(
    artifacts: list[Artifact], theme: str | None, difficulty: Difficulty | None
) -> Artifact | None:
    """A request without a difficulty keeps the original heritage corpus.

    Difficulty is strict: Easy never falls back to Hard. Theme falls back only
    inside the chosen difficulty when that theme has no published artifact.
    """
    level = difficulty or "hard"
    pool = [artifact for artifact in artifacts if artifact.difficulty == level]
    if not pool:
        return None
    if theme:
        themed = [artifact for artifact in pool if artifact.theme == theme]
        if themed:
            pool = themed
    return random.choice(pool) if pool else None


def _require_owned(db: Session, user: User, session_id: str) -> SessionRow:
    row = db.get(SessionRow, session_id)
    if row is None or row.user_id != user.id:
        raise APIError(404, "VALIDATION_ERROR", "That expedition was not found")
    return row


def _reject_active(db: Session, turn: Turn, active_id: str) -> JSONResponse:
    problem = {
        "type": "https://mobiclues.app/errors/SESSION_ACTIVE",
        "title": "An expedition is already open",
        "status": 409,
        "code": "SESSION_ACTIVE",
        "detail": "Finish the open expedition before starting another.",
        "retryable": False,
        "session_id": active_id,
    }
    if request_id := request_id_var.get():
        problem["request_id"] = request_id
    finish_turn(db, turn, status="rejected", body=problem, http_status=409)
    return JSONResponse(problem, status_code=409, media_type="application/problem+json")


@router.post("/v1/sessions", response_model=SessionBody, status_code=201)
def start_session(
    body: SessionStart,
    response: Response,
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
) -> SessionBody | Response:
    """Start an expedition and return the first clue, without the artifact name."""
    digest = request_hash(
        body.model_dump(exclude={"difficulty"} if body.difficulty is None else None)
    )
    turn, replay = claim_turn(
        db,
        user_id=user.id,
        session_id=None,
        key=idempotency_key,
        kind="chat",
        digest=digest,
    )
    if replay is not None:
        if replay["http_status"] == 409:
            return JSONResponse(
                replay["body"],
                status_code=409,
                headers={"Idempotent-Replay": "true"},
                media_type="application/problem+json",
            )
        response.headers["Idempotent-Replay"] = "true"
        response.status_code = int(replay["http_status"])
        return SessionBody.model_validate(replay["body"])
    if user.consented_at is None:
        fail_turn(db, turn, "VALIDATION_ERROR")
        raise APIError(
            422,
            "VALIDATION_ERROR",
            "Consent is required",
            detail="Consent before a session is stored.",
        )
    active_owner = select(SessionRow.id).where(
        SessionRow.user_id == user.id, SessionRow.status == "active"
    )
    active = db.scalar(active_owner)
    if active is not None:
        return _reject_active(db, turn, active)
    artifacts = list(db.scalars(select(Artifact).where(Artifact.status == "published")))
    artifact = pick_artifact(artifacts, body.theme, body.difficulty)
    if artifact is None:
        fail_turn(db, turn, "VALIDATION_ERROR")
        level = body.difficulty or "hard"
        raise APIError(
            422,
            "VALIDATION_ERROR",
            f"No {level} artifact is available",
            detail="Seed the corpus, or pick the other difficulty.",
        )
    settings = get_settings()
    row = SessionRow(
        id=uuid7(),
        user_id=user.id,
        artifact_id=artifact.id,
        status="active",
        round_no=1,
        max_rounds=settings.max_rounds,
        clue_level=1,
        best_aggregate=None,
        version=1,
        theme=artifact.theme,
        fusion_round=None,
        started_at=datetime.now(UTC),
        ended_at=None,
    )
    payload = public_session(row, db)
    try:
        db.add(row)
        db.flush()
        turn.session_id = row.id
        finish_turn(
            db, turn, status="completed", body=payload.model_dump(mode="json"), http_status=201
        )
    except IntegrityError:
        db.rollback()
        active = db.scalar(active_owner)
        if active is None:
            raise
        return _reject_active(db, turn, active)
    return payload


@router.get("/v1/sessions/active", response_model=SessionBody)
def active_session(
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
) -> SessionBody:
    """Return the open expedition, or 404 when none is open."""
    row = db.scalar(
        select(SessionRow).where(SessionRow.user_id == user.id, SessionRow.status == "active")
    )
    if row is None:
        raise APIError(404, "VALIDATION_ERROR", "No expedition is open")
    return public_session(row, db)


@router.get("/v1/sessions/{id}", response_model=SessionBody)
def read_session(
    id: str,
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
) -> SessionBody:
    """Return one expedition owned by the signed-in player."""
    return public_session(_require_owned(db, user, id), db)


@router.get("/v1/artifacts/{id}/image")
def artifact_image(id: str) -> Response:
    """Return the published picture for an artifact."""
    data = load_artifact_image(get_blob_store(), id)
    if data is None:
        raise APIError(404, "VALIDATION_ERROR", "That picture was not found")
    return Response(
        content=data,
        media_type="image/jpeg",
        headers={"Cache-Control": "no-store"},
    )


@router.post("/v1/sessions/{id}/end", response_model=Reveal)
def end_session(
    id: str,
    response: Response,
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
) -> Reveal:
    """End the expedition and return the reveal."""
    digest = request_hash({"action": "end", "session_id": id})
    turn, replay = claim_turn(
        db, user_id=user.id, session_id=id, key=idempotency_key, kind="chat", digest=digest
    )
    if replay is not None and int(replay["http_status"]) == 200:
        response.headers["Idempotent-Replay"] = "true"
        return Reveal.model_validate(replay["body"])
    game = _require_owned(db, user, id)
    artifact = db.get(Artifact, game.artifact_id)
    if artifact is None:
        fail_turn(db, turn, "INTERNAL")
        raise APIError(500, "INTERNAL", "The hidden artifact is missing")
    if game.status == "active":
        game.status = "ended"
        game.ended_at = datetime.now(UTC)
        game.version += 1
    reveal = build_reveal(db, game, artifact)
    turn.session_id = game.id
    finish_turn(db, turn, status="completed", body=reveal.model_dump(mode="json"), http_status=200)
    return reveal
