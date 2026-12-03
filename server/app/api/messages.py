import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Header
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.read import read_once
from app.agents.schemas import TutorReply
from app.agents.tutor import _shorten
from app.api.deps import get_db, require_user
from app.api.errors import PROBLEM_RESPONSES, APIError
from app.api.inventory import owned_active, scored_item
from app.api.schemas import Attachment, ChatRequest, Message, MessageList, MessagePage
from app.api.sessions import current_clue
from app.config import Settings, get_settings
from app.core import tutoring
from app.core.idempotency import claim_turn, fail_turn, request_hash
from app.core.ids import uuid7
from app.core.round_graph import run_round
from app.db.models import AICall, Discovery, Turn, User
from app.db.models import Item as ItemRow
from app.db.models import Message as MessageRow
from app.db.models import Session as SessionRow
from app.providers.base import ImagePart, LLMResult, TextPart
from app.providers.registry import llm_for
from app.safety.photo_advice import (
    PHOTO_PRIVACY,
    SAFE_PHOTO,
    private_photo_risk,
    repeats_sensitive_suggestion,
)
from app.storage.blobs import get_blob
from app.storage.store import StorageError, get_blob_store

_CHAT_PROMPT = Path(__file__).resolve().parents[1] / "agents" / "prompts" / "chat.v2.md"
_HISTORY = 20

router = APIRouter(responses=PROBLEM_RESPONSES)
_recent: dict[str, list[float]] = {}


def history_parts(
    rows: list[tuple[str, str | None, str, str | None]],
    latest: str,
    *,
    item_note: str | None = None,
    clue: str | None = None,
    image: bytes | None = None,
) -> list[TextPart | ImagePart]:
    """Earlier turns, the item being asked about, then the new learner message."""
    parts: list[TextPart | ImagePart] = []
    for role, agent, text, about in rows:
        if agent == "merchant":
            continue
        speaker = "Learner" if role == "user" else "Tutor"
        line = f"{speaker}: {text}"
        if about:
            line = f"{line}\nItem discussed: {about}"
        parts.append(TextPart(text=line))
    if clue:
        parts.append(TextPart(text=f"Clue already shown to the learner: {clue}"))
    if item_note:
        parts.append(TextPart(text=f"Attached item: {item_note}"))
    if image:
        parts.append(ImagePart(data=image))
    parts.append(TextPart(text=f"Learner: {latest}"))
    return parts


def item_note(row: ItemRow) -> str:
    materials = (
        ", ".join(str(part) for part in row.materials) if isinstance(row.materials, list) else ""
    )
    features = (
        ", ".join(str(part) for part in row.visual_features)
        if isinstance(row.visual_features, list)
        else ""
    )
    return f"{row.title}. {row.description} Materials: {materials}. Features: {features}."


def _allow(user_id: str, limit: int) -> bool:
    now = time.time()
    recent = [stamp for stamp in _recent.get(user_id, []) if now - stamp < 60]
    if len(recent) >= limit:
        _recent[user_id] = recent
        return False
    recent.append(now)
    _recent[user_id] = recent
    return True


@router.post("/v1/sessions/{id}/messages", response_model=MessageList)
async def send_message(
    id: str,
    body: ChatRequest,
    response: Response,
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
) -> MessageList:
    """Send a chat message in a session, optionally about an attached item."""
    settings = get_settings()
    digest = request_hash(
        body.model_dump(
            exclude=({"action", "peers", "reflection", "planned_pair_ids"} - body.model_fields_set)
            | {"session_version"}
        )
    )
    turn, replay = claim_turn(
        db,
        user_id=user.id,
        session_id=id,
        key=idempotency_key,
        kind="chat",
        digest=digest,
    )
    if replay is not None and int(replay["http_status"]) == 200:
        response.headers["Idempotent-Replay"] = "true"
        saved = MessageList.model_validate(replay["body"])
        existing = db.get(SessionRow, id)
        if existing:
            visible = {m.id: m.text for m in _session_messages(db, existing)}
            for message in saved.messages:
                message.text = visible[message.id]
        return saved
    game = db.get(SessionRow, id)
    if game is None or game.user_id != user.id or game.deleted_at is not None:
        fail_turn(db, turn, "VALIDATION_ERROR")
        raise APIError(404, "VALIDATION_ERROR", "That session was not found")
    if not _allow(user.id, settings.chat_per_minute):
        fail_turn(db, turn, "RATE_LIMITED")
        raise APIError(429, "RATE_LIMITED", "Slow down a moment")
    if game.workflow_version == "learning_v1":
        try:
            return await run_round(db, settings, game, turn, body)
        except APIError as exc:
            if turn.status == "pending":
                fail_turn(db, turn, exc.code)
            raise
    version = game.version
    clue = current_clue(db, game)
    return await _converse(
        db,
        settings,
        user_id=user.id,
        session_id=id,
        turn=turn,
        body=body,
        clue=clue.text if clue is not None else None,
        expected_version=version,
    )


@router.post("/v1/messages", response_model=MessageList)
async def send_desk_message(
    body: ChatRequest,
    response: Response,
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
) -> MessageList:
    """Ask the tutor about an inventory item when no session is open."""
    settings = get_settings()
    if not _allow(user.id, settings.chat_per_minute):
        raise APIError(429, "RATE_LIMITED", "Slow down a moment", retryable=False)
    digest = request_hash(
        body.model_dump(
            exclude=({"action", "peers", "reflection", "planned_pair_ids"} - body.model_fields_set)
            | {"session_version"}
        )
    )
    turn, replay = claim_turn(
        db,
        user_id=user.id,
        session_id=None,
        key=idempotency_key,
        kind="chat",
        digest=digest,
    )
    if replay is not None and int(replay["http_status"]) == 200:
        response.headers["Idempotent-Replay"] = "true"
        saved = MessageList.model_validate(replay["body"])
        _protect_photo_history(saved.messages)
        return saved
    return await _converse(
        db,
        settings,
        user_id=user.id,
        session_id=None,
        turn=turn,
        body=body,
        clue=None,
        expected_version=None,
    )


async def _converse(
    db: Session,
    settings: Settings,
    *,
    user_id: str,
    session_id: str | None,
    turn: Turn,
    body: ChatRequest,
    clue: str | None,
    expected_version: int | None,
) -> MessageList:
    row = _owned_item(db, user_id, body.item_id, turn)
    note = item_note(row) if row is not None else None
    if row is not None:
        discovery = db.get(Discovery, row.id)
        game = db.get(SessionRow, session_id) if session_id else None
        learning = game is not None and game.workflow_version == "learning_v1"
        if (discovery is not None and discovery.session_id != session_id) or (
            learning and not discovery
        ):
            fail_turn(db, turn, "ITEM_NOT_OWNED")
            raise APIError(403, "ITEM_NOT_OWNED", "Choose an item from this session")
        if discovery is not None:
            note = scored_item(db, row, None).model_dump_json(exclude_none=True)
    image_sha = row.image_sha256 if row else None
    turn_id = turn.id
    query = select(MessageRow)
    if session_id is None:
        query = query.join(Turn, MessageRow.turn_id == Turn.id).where(
            MessageRow.session_id.is_(None), Turn.user_id == user_id
        )
    else:
        query = query.where(MessageRow.session_id == session_id)
    ordered = query.order_by(MessageRow.created_at.desc(), MessageRow.id.desc()).limit(_HISTORY)
    earlier = list(db.scalars(ordered))
    earlier.reverse()
    notes = _notes_for(db, [row.attachment_item_id for row in earlier])
    prior = [
        (row.role, row.agent, row.text, notes.get(row.attachment_item_id or "")) for row in earlier
    ]
    db.rollback()
    picture = _item_photo(image_sha)
    llm = llm_for(settings, "tutor")
    temperature = settings.temperatures["tutor"]

    async def _ask() -> LLMResult[BaseModel]:
        return await llm.generate_json(
            system=_CHAT_PROMPT.read_text(encoding="utf-8") + "\n" + PHOTO_PRIVACY,
            parts=history_parts(prior, body.text, item_note=note, clue=clue, image=picture),
            schema=TutorReply,
            temperature=temperature,
            seed=1,
            timeout_s=settings.text_timeout_s,
        )

    result = await read_once(_ask, "The tutor could not answer")
    reply = result.value if isinstance(result.value, TutorReply) else None
    text = _shorten(reply.text) if reply and reply.text else "What would you like to know about it?"
    if private_photo_risk(text) or repeats_sensitive_suggestion(text, body.text):
        text = SAFE_PHOTO
    now = datetime.now(UTC)
    messages = [
        Message(
            id=uuid7(),
            role="user",
            agent=None,
            text=body.text,
            attachment=Attachment(type="item", item_id=body.item_id) if body.item_id else None,
            created_at=now,
        ),
        Message(
            id=uuid7(),
            role="agent",
            agent="tutor",
            text=text,
            attachment=None,
            created_at=now + timedelta(seconds=1),
        ),
    ]
    stored = db.get(Turn, turn_id)
    if stored is None:
        raise APIError(500, "INTERNAL", "The turn was lost")
    turn = stored
    if session_id is not None and expected_version is not None:
        fresh = db.get_one(SessionRow, session_id)
        if fresh.version != expected_version:
            fail_turn(db, turn, "VERSION_CONFLICT")
            raise APIError(409, "VERSION_CONFLICT", "The session moved on")
    for message in messages:
        db.add(
            MessageRow(
                id=message.id,
                session_id=session_id,
                turn_id=turn.id,
                role=message.role,
                agent=message.agent,
                text=message.text,
                attachment_item_id=body.item_id if message.role == "user" else None,
                created_at=message.created_at,
            )
        )
    turn.status = "completed"
    db.add(
        AICall(
            id=uuid7(),
            turn_id=turn.id,
            agent="tutor",
            provider=settings.provider("tutor"),
            model_id=result.model_id,
            prompt_version="v2",
            temperature=temperature,
            latency_ms=result.latency_ms,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            est_cost_usd=result.est_cost_usd,
            outcome="ok",
            created_at=now,
        )
    )
    payload = MessageList(messages=messages)
    turn.response_json = {"http_status": 200, "body": payload.model_dump(mode="json")}
    turn.completed_at = now
    db.commit()
    return payload


def _owned_item(db: Session, user_id: str, item_id: str | None, turn: Turn) -> ItemRow | None:
    if item_id is None:
        return None
    row = db.get(ItemRow, item_id)
    if not owned_active(row, user_id):
        fail_turn(db, turn, "VALIDATION_ERROR")
        raise APIError(404, "VALIDATION_ERROR", "That item was not found")
    return row


def _item_photo(image_sha: str | None) -> bytes | None:
    if not image_sha:
        return None
    try:
        return get_blob(get_blob_store(), image_sha)
    except (OSError, StorageError):
        return None


def _notes_for(db: Session, item_ids: list[str | None]) -> dict[str, str]:
    wanted = [item_id for item_id in item_ids if item_id]
    if not wanted:
        return {}
    rows = db.scalars(select(ItemRow).where(ItemRow.id.in_(wanted))).all()
    return {row.id: item_note(row) for row in rows}


def _public_message(row: MessageRow) -> Message:
    attachment = None
    if row.attachment_item_id:
        attachment = Attachment(type="item", item_id=row.attachment_item_id)
    return Message(
        id=row.id,
        entry_type=row.entry_type,
        peer_number=row.peer_number,
        role=row.role,  # type: ignore[arg-type]
        agent=row.agent,  # type: ignore[arg-type]
        text=row.text,
        attachment=attachment,
        created_at=row.created_at,
    )


def _protect_photo_history(messages: list[Message]) -> None:
    previous = ""
    for message in messages:
        if message.role == "user":
            previous = message.text
        elif message.role == "agent" and (
            private_photo_risk(message.text) or repeats_sensitive_suggestion(message.text, previous)
        ):
            message.text = "Which everyday detail helped you develop your idea?"


def _session_messages(db: Session, game: SessionRow) -> list[Message]:
    rows = db.scalars(
        select(MessageRow)
        .where(MessageRow.session_id == game.id)
        .order_by(MessageRow.created_at, MessageRow.id)
    )
    messages = [_public_message(row) for row in rows]
    if game.workflow_version == "learning_v1" and game.status == "active":
        artifact, targets = tutoring.session_targets(db, game)
        dialogue: list[dict[str, object]] = [
            {"role": m.role, "type": m.entry_type, "text": m.text} for m in messages
        ]
        tutoring.protect_history(artifact, tutoring.track_rules(db, artifact, targets), dialogue)
        for message, line in zip(messages, dialogue, strict=True):
            message.text = str(line["text"])
    else:
        _protect_photo_history(messages)
    return messages


@router.get("/v1/sessions/{id}/messages", response_model=MessagePage)
def list_messages(
    id: str,
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
    after: str | None = None,
    limit: int = 50,
) -> MessagePage:
    """List chat messages for one session."""
    game = db.get(SessionRow, id)
    if game is None or game.user_id != user.id or game.deleted_at is not None:
        raise APIError(404, "VALIDATION_ERROR", "That session was not found")
    limit = max(1, min(limit, 100))
    rows = _session_messages(db, game)
    if after:
        ids = [row.id for row in rows]
        if after in ids:
            rows = rows[ids.index(after) + 1 :]
    page = rows[:limit]
    next_id = page[-1].id if len(rows) > limit else None
    return MessagePage(messages=page, next=next_id)


@router.get("/v1/messages", response_model=MessagePage)
def list_desk_messages(
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
    after: str | None = None,
    limit: int = 50,
) -> MessagePage:
    """Messages asked outside a session."""
    limit = max(1, min(limit, 100))
    rows = list(
        db.scalars(
            select(MessageRow)
            .join(Turn, MessageRow.turn_id == Turn.id)
            .where(MessageRow.session_id.is_(None), Turn.user_id == user.id)
            .order_by(MessageRow.created_at, MessageRow.id)
        )
    )
    messages = [_public_message(row) for row in rows]
    _protect_photo_history(messages)
    if after:
        ids = [message.id for message in messages]
        if after in ids:
            messages = messages[ids.index(after) + 1 :]
    page = messages[:limit]
    next_id = page[-1].id if len(messages) > limit else None
    return MessagePage(messages=page, next=next_id)
