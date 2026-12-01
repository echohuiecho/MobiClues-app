from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_user
from app.api.errors import APIError
from app.config import get_settings
from app.core.ids import uuid7
from app.db.models import AICall, Event, Turn, User
from app.db.models import Session as SessionRow

router = APIRouter()


class QuizBody(BaseModel):
    phase: Literal["before", "after"]
    answers: list[int] = Field(min_length=3, max_length=3)


@router.post("/v1/sessions/{id}/quiz", status_code=204)
def quiz(
    id: str,
    body: QuizBody,
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    """Store a before or after quiz. Off unless the quiz feature is enabled."""
    if not get_settings().quiz_enabled:
        raise APIError(404, "VALIDATION_ERROR", "The quiz is not enabled")
    game = db.get(SessionRow, id)
    if game is None or game.user_id != user.id or game.deleted_at is not None:
        raise APIError(404, "VALIDATION_ERROR", "That session was not found")
    db.add(
        Event(
            id=uuid7(),
            session_id=id,
            user_id=user.id,
            turn_id=None,
            type=f"quiz.{body.phase}",
            payload={"answers": body.answers},
            created_at=datetime.now(UTC),
        )
    )
    db.commit()


@router.get("/v1/sessions/{id}/progress")
def progress(
    id: str,
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    """Stream turn stage names. Off unless progress streaming is enabled."""
    if not get_settings().progress_stream:
        raise APIError(404, "VALIDATION_ERROR", "Progress streaming is off")
    game = db.get(SessionRow, id)
    if game is None or game.user_id != user.id or game.deleted_at is not None:
        raise APIError(404, "VALIDATION_ERROR", "That session was not found")
    turn = db.scalar(select(Turn).where(Turn.session_id == id).order_by(Turn.created_at.desc()))
    stages = list(turn.timings_ms) if turn is not None and isinstance(turn.timings_ms, dict) else []
    body = "".join(f"data: {stage}\n\n" for stage in stages)
    return Response(content=body, media_type="text/event-stream")


@router.get("/dev/metrics", response_class=HTMLResponse)
def metrics(db: Annotated[Session, Depends(get_db)]) -> HTMLResponse:
    """Show session, turn, and model-call counts. Only answers in dev."""
    if get_settings().env != "dev":
        raise APIError(404, "VALIDATION_ERROR", "Not found")
    sessions = db.scalar(select(func.count()).select_from(SessionRow)) or 0
    turns = db.scalar(select(func.count()).select_from(Turn)) or 0
    calls = db.scalar(select(func.count()).select_from(AICall)) or 0
    html = (
        "<html><body><h1>MobiClues</h1>"
        f"<p>sessions {sessions}</p><p>turns {turns}</p><p>calls {calls}</p>"
        "</body></html>"
    )
    return HTMLResponse(html)
