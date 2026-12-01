import hashlib
import json
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Header, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_user
from app.api.errors import PROBLEM_RESPONSES, APIError
from app.api.schemas import (
    EvaluateRequest,
    FusionRequest,
    GuessRequest,
    GuessResult,
    Message,
    TurnResult,
)
from app.config import get_settings
from app.core.evaluate import evaluate_turn
from app.core.fusion import fusion_turn
from app.core.idempotency import claim_turn, fail_turn, finish_turn, request_hash
from app.core.orchestrator import EmptyFinder, EmptyReader, capture_turn
from app.core.referee import judge_guess
from app.core.reveal import build_reveal
from app.core.round_graph import DiscoveryInput, run_round
from app.db.models import Artifact, Discovery, User
from app.db.models import Guess as GuessRow
from app.db.models import Item as ItemRow
from app.db.models import Message as MessageRow
from app.db.models import Session as SessionRow

router = APIRouter(responses=PROBLEM_RESPONSES)


@router.post("/v1/sessions/{id}/turns/capture", response_model=TurnResult)
async def capture(
    id: str,
    request: Request,
    response: Response,
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
    if_match: Annotated[str, Header(alias="If-Match")],
    image: Annotated[UploadFile, File()],
    meta: Annotated[str, Form()],
) -> TurnResult:
    """Photograph an object. Learning sessions accept an optional learner_note in the meta JSON."""
    raw = await image.read()
    digest = request_hash({"meta": meta, "sha256": hashlib.sha256(raw).hexdigest()})
    turn, replay = claim_turn(
        db,
        user_id=user.id,
        session_id=id,
        key=idempotency_key,
        kind="capture",
        digest=digest,
    )
    if replay is not None:
        response.headers["Idempotent-Replay"] = "true"
        if int(replay["http_status"]) != 200:
            body = replay["body"]
            raise APIError(
                int(replay["http_status"]),
                str(body.get("code", "INTERNAL")),
                str(body.get("title", "Rejected")),
                body.get("detail"),
            )
        return TurnResult.model_validate(replay["body"])
    game = db.get(SessionRow, id)
    if game is None or game.user_id != user.id or game.deleted_at is not None:
        fail_turn(db, turn, "VALIDATION_ERROR")
        raise APIError(404, "VALIDATION_ERROR", "That session was not found")
    finder = getattr(request.app.state, "face_finder", EmptyFinder())
    reader = getattr(request.app.state, "text_reader", EmptyReader())
    try:
        if game.workflow_version == "learning_v1":
            try:
                metadata = json.loads(meta)
            except ValueError as exc:
                raise APIError(422, "VALIDATION_ERROR", "Invalid photo metadata") from exc
            if not isinstance(metadata, dict):
                raise APIError(422, "VALIDATION_ERROR", "Expected photo metadata")
            note = metadata.get("learner_note")
            if note is not None and (not isinstance(note, str) or len(note) > 300):
                raise APIError(422, "VALIDATION_ERROR", "Use a note of up to 300 characters")
            return await run_round(
                db,
                get_settings(),
                game,
                turn,
                DiscoveryInput(if_match, photo=raw, note=note, finder=finder, reader=reader),
            )
        return await capture_turn(
            db,
            settings=get_settings(),
            turn=turn,
            session=game,
            match=if_match,
            image_bytes=raw,
            finder=finder,
            reader=reader,
            fault=getattr(request.app.state, "fault", None),
        )
    except APIError as exc:
        if turn.status == "pending":
            fail_turn(db, turn, exc.code, exc.detail)
        raise


@router.post("/v1/sessions/{id}/turns/fusion", response_model=TurnResult)
async def fuse(
    id: str,
    body: FusionRequest,
    request: Request,
    response: Response,
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
    if_match: Annotated[str, Header(alias="If-Match")],
) -> TurnResult:
    """Fuse two owned items into one new card and score it."""
    digest = request_hash(body.model_dump(exclude_none=True))
    turn, replay = claim_turn(
        db,
        user_id=user.id,
        session_id=id,
        key=idempotency_key,
        kind="fusion",
        digest=digest,
    )
    if replay is not None:
        response.headers["Idempotent-Replay"] = "true"
        code = int(replay["http_status"])
        if code != 200:
            problem = replay["body"]
            raise APIError(code, str(problem["code"]), str(problem["title"]), problem.get("detail"))
        return TurnResult.model_validate(replay["body"])
    game = db.get(SessionRow, id)
    left = db.get(ItemRow, body.item_a_id)
    right = db.get(ItemRow, body.item_b_id)
    if game is None or game.user_id != user.id or game.deleted_at is not None:
        fail_turn(db, turn, "VALIDATION_ERROR")
        raise APIError(404, "VALIDATION_ERROR", "That session was not found")
    if (
        left is None
        or right is None
        or left.owner_id != user.id
        or right.owner_id != user.id
        or left.discarded_at is not None
        or right.discarded_at is not None
    ):
        fail_turn(db, turn, "ITEM_NOT_OWNED")
        raise APIError(403, "ITEM_NOT_OWNED", "That item isn't in your inventory")
    if left.id == right.id:
        fail_turn(db, turn, "SAME_ITEM")
        raise APIError(422, "SAME_ITEM", "Choose two different items")
    if game.workflow_version == "learning_v1":
        try:
            return await run_round(
                db,
                get_settings(),
                game,
                turn,
                DiscoveryInput(
                    if_match,
                    parents=(left, right),
                    note=body.learner_note,
                    finder=getattr(request.app.state, "face_finder", EmptyFinder()),
                    reader=getattr(request.app.state, "text_reader", EmptyReader()),
                ),
            )
        except APIError as exc:
            if turn.status == "pending":
                fail_turn(db, turn, exc.code)
            raise
    if any(db.get(Discovery, item.id) is not None for item in (left, right)):
        fail_turn(db, turn, "ITEM_NOT_OWNED")
        raise APIError(403, "ITEM_NOT_OWNED", "Choose items from this session")
    if game.fusion_round == game.round_no:
        finish_turn(
            db,
            turn,
            status="rejected",
            http_status=429,
            body={
                "code": "FUSION_LIMIT",
                "title": "You've already fused this round",
                "detail": "Wait for the next round.",
            },
        )
        raise APIError(429, "FUSION_LIMIT", "You've already fused this round")
    try:
        return await fusion_turn(
            db,
            settings=get_settings(),
            turn=turn,
            session=game,
            match=if_match,
            left=left,
            right=right,
        )
    except APIError as exc:
        if turn.status == "pending":
            fail_turn(db, turn, exc.code, exc.detail)
        raise


@router.post("/v1/sessions/{id}/turns/evaluate", response_model=TurnResult)
async def evaluate(
    id: str,
    body: EvaluateRequest,
    response: Response,
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
    if_match: Annotated[str, Header(alias="If-Match")],
) -> TurnResult:
    """Get a relevance score for an item the learner already owns."""
    digest = request_hash(body.model_dump())
    turn, replay = claim_turn(
        db,
        user_id=user.id,
        session_id=id,
        key=idempotency_key,
        kind="evaluate",
        digest=digest,
    )
    if replay is not None and int(replay["http_status"]) == 200:
        response.headers["Idempotent-Replay"] = "true"
        return TurnResult.model_validate(replay["body"])
    game = db.get(SessionRow, id)
    item = db.get(ItemRow, body.item_id)
    if game is None or game.user_id != user.id or game.deleted_at is not None or item is None:
        fail_turn(db, turn, "VALIDATION_ERROR")
        raise APIError(404, "VALIDATION_ERROR", "That item was not found")
    if game.workflow_version == "learning_v1" or db.get(Discovery, item.id) is not None:
        fail_turn(db, turn, "VALIDATION_ERROR")
        raise APIError(
            409, "VALIDATION_ERROR", "Discovery already records each learning item’s score"
        )
    try:
        return await evaluate_turn(
            db,
            settings=get_settings(),
            turn=turn,
            session=game,
            match=if_match,
            item=item,
            note=body.text,
        )
    except APIError as exc:
        if turn.status == "pending":
            fail_turn(db, turn, exc.code, exc.detail)
        raise


@router.post("/v1/sessions/{id}/guess", response_model=GuessResult)
def guess(
    id: str,
    body: GuessRequest,
    response: Response,
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
    if_match: Annotated[str, Header(alias="If-Match")],
) -> GuessResult:
    """Judge a guess and reveal the artifact when it is correct."""
    from app.core.ids import uuid7
    from app.core.versions import require_version

    digest = request_hash(body.model_dump())
    turn, replay = claim_turn(
        db, user_id=user.id, session_id=id, key=idempotency_key, kind="guess", digest=digest
    )
    if replay is not None and int(replay["http_status"]) == 200:
        response.headers["Idempotent-Replay"] = "true"
        return GuessResult.model_validate(replay["body"])
    game = db.get(SessionRow, id)
    if game is None or game.user_id != user.id or game.deleted_at is not None:
        fail_turn(db, turn, "VALIDATION_ERROR")
        raise APIError(404, "VALIDATION_ERROR", "That session was not found")
    if game.workflow_version == "learning_v1":
        fail_turn(db, turn, "VALIDATION_ERROR")
        raise APIError(409, "VALIDATION_ERROR", "Discuss your guess with the tutor")
    require_version(game, if_match)
    artifact = db.get(Artifact, game.artifact_id)
    if artifact is None:
        fail_turn(db, turn, "INTERNAL")
        raise APIError(500, "INTERNAL", "The hidden artifact is missing")
    verdict = judge_guess(body.text, artifact)
    now = datetime.now(UTC)
    game.version += 1
    reveal = None
    if verdict.correct:
        game.status = "won"
        game.ended_at = now
        reveal = build_reveal(db, game, artifact)
        text = "Yes. That is the artifact."
    else:
        text = "Not this time. Look again at how it is used."
    message = Message(
        id=uuid7(),
        role="agent",
        agent="referee",
        text=text,
        attachment=None,
        created_at=now,
    )
    db.add(
        MessageRow(
            id=message.id,
            session_id=id,
            turn_id=turn.id,
            role="agent",
            agent="referee",
            text=text,
            attachment_item_id=None,
            created_at=now,
        )
    )
    db.add(
        GuessRow(
            id=uuid7(),
            session_id=id,
            turn_id=turn.id,
            text=body.text,
            reason=body.reason,
            correct=verdict.correct,
            method=verdict.method,
            confidence=verdict.confidence,
        )
    )
    from app.api.sessions import public_session

    result = GuessResult(
        correct=verdict.correct,
        messages=[message],
        session=public_session(game, db),
        reveal=reveal,
    )
    turn.status = "completed"
    turn.response_json = {"http_status": 200, "body": result.model_dump(mode="json")}
    turn.completed_at = now
    db.commit()
    return result
