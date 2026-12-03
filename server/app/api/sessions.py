import random
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Response
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import case, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agents.tutoring import TutorRun
from app.api.deps import get_db, require_user
from app.api.errors import PROBLEM_RESPONSES, APIError
from app.api.schemas import (
    Clue,
    Difficulty,
    FinalSelection,
    Reveal,
    SessionRename,
    SessionStart,
    SessionSummary,
)
from app.api.schemas import Session as SessionBody
from app.config import get_settings
from app.core import curated, tutoring
from app.core.idempotency import claim_turn, fail_turn, finish_turn, request_hash
from app.core.ids import uuid7
from app.core.reveal import build_reveal
from app.core.versions import require_version
from app.db.models import (
    Artifact,
    CorpusPublication,
    CorpusRevision,
    Discovery,
    Event,
    FinalSubmission,
    Item,
    LearningAction,
    Message,
    Participant,
    SessionCorpus,
    SessionRound,
    TrackAssignment,
    Turn,
    User,
)
from app.db.models import Clue as ClueRow
from app.db.models import Session as SessionRow
from app.observability import request_id_var
from app.storage.artifact_images import load_artifact_image
from app.storage.store import get_blob_store

router = APIRouter(responses=PROBLEM_RESPONSES)


def current_clue(db: Session, row: SessionRow) -> Clue | None:
    """The clue for the round that is about to be played."""
    if row.workflow_version == "learning_v1":
        clue = db.scalar(
            select(ClueRow)
            .join(SessionRound, SessionRound.latest_clue_id == ClueRow.id)
            .where(SessionRound.session_id == row.id, SessionRound.round_no <= row.round_no)
            .order_by(SessionRound.round_no.desc())
            .limit(1)
        )
    else:
        clue = db.scalar(
            select(ClueRow).where(ClueRow.session_id == row.id).order_by(ClueRow.id.desc()).limit(1)
        )
    if clue:
        return Clue(level=1, dimension=clue.dimension, text=clue.text)
    artifact = db.get(Artifact, row.artifact_id)
    if artifact is not None and row.workflow_version == "learning_v1" and row.id:
        artifact = curated.assigned(db, row.id, artifact)
    ladder = artifact.clue_ladder if artifact is not None else None
    if not isinstance(ladder, list) or not ladder:
        return None
    return Clue(level=1, dimension="conceptual", text=str(ladder[0]))


def _difficulty(db: Session | None, row: SessionRow) -> Difficulty | None:
    if db is None or row.workflow_version == "learning_v1":
        return None
    artifact = db.get(Artifact, row.artifact_id)
    if artifact is None:
        return None
    return "easy" if artifact.difficulty == "easy" else "hard"


def public_session(row: SessionRow, db: Session | None = None) -> SessionBody:
    snapshot = (
        db.get(SessionRound, (row.id, row.round_no))
        if db is not None and row.workflow_version == "learning_v1"
        else None
    )
    return SessionBody(
        title=row.title,
        started_at=row.started_at,
        learning=tutoring.public_progress(snapshot, db) if snapshot else None,
        id=row.id,
        status=row.status,  # type: ignore[arg-type]
        round_no=row.round_no,
        max_rounds=row.max_rounds,
        clue_level=1,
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
    pool = [
        artifact
        for artifact in artifacts
        if artifact.difficulty == level and artifact.theme != "history"
    ]
    if not pool:
        return None
    if theme:
        themed = [artifact for artifact in pool if artifact.theme == theme]
        if themed:
            pool = themed
    return random.choice(pool) if pool else None


def _require_owned(db: Session, user: User, session_id: str) -> SessionRow:
    row = db.get(SessionRow, session_id)
    if row is None or row.user_id != user.id or row.deleted_at is not None:
        raise APIError(404, "VALIDATION_ERROR", "That session was not found")
    return row


def _reject_active(db: Session, turn: Turn, active_id: str) -> JSONResponse:
    problem = {
        "type": "https://mobiclues.app/errors/SESSION_ACTIVE",
        "title": "A session is already open",
        "status": 409,
        "code": "SESSION_ACTIVE",
        "detail": "Finish the open session before starting another.",
        "retryable": False,
        "session_id": active_id,
    }
    if request_id := request_id_var.get():
        problem["request_id"] = request_id
    finish_turn(db, turn, status="rejected", body=problem, http_status=409)
    return JSONResponse(problem, status_code=409, media_type="application/problem+json")


@router.get("/v1/learning/tracks", response_model=list[str])
def learning_tracks(
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[str]:
    """Return the tracks with a searchable corpus, without exposing their targets."""
    return list(
        db.scalars(
            select(CorpusRevision.track)
            .join(CorpusPublication, CorpusPublication.revision_id == CorpusRevision.id)
            .distinct()
            .order_by(CorpusRevision.track)
        )
    )


@router.post("/v1/sessions", response_model=SessionBody, status_code=201)
async def start_session(
    body: SessionStart,
    response: Response,
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
) -> SessionBody | Response:
    """Start a learning session and return the opening riddle, without the artifact name."""
    digest = request_hash(
        body.model_dump(
            exclude={field for field in ("difficulty", "workflow") if getattr(body, field) is None}
            | (set() if body.multiple_sessions else {"multiple_sessions"})
        )
    )
    turn, replay = claim_turn(
        db,
        user_id=user.id,
        session_id=None,
        assigns_session=True,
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
    multiple = body.multiple_sessions and body.workflow == "learning_v1"
    active = (
        None
        if multiple
        else db.scalar(
            active_owner.order_by(SessionRow.started_at.desc(), SessionRow.id.desc()).limit(1)
        )
    )
    if active is not None:
        return _reject_active(db, turn, active)
    study = body.workflow == "learning_v1"
    publications = curated.published(db, body.theme) if study else []
    artifacts = (
        []
        if publications
        else list(db.scalars(select(Artifact).where(Artifact.status == "published")))
    )
    pin = None
    track_rows = []
    assignment_no = None
    if study:
        history = db.execute(
            select(
                SessionRow.artifact_id,
                func.count(),
                func.count().filter(SessionRow.user_id == user.id),
                func.max(case((SessionRow.user_id == user.id, SessionRow.assignment_no))),
            )
            .where(SessionRow.workflow_version == "learning_v1")
            .group_by(SessionRow.artifact_id)
        ).all()
        counts = {aid: (personal, total) for aid, total, personal, _ in history}
        assignment_no = 1 + max((number or 0 for _, _, _, number in history), default=0)

        def rank(aid: str) -> tuple[int, int, str]:
            personal, total = counts.get(aid, (0, 0))
            return personal, total, aid

        eligible = [
            a
            for a in artifacts
            if (not body.theme or a.theme == body.theme)
            and a.sources
            and a.reveal.get("summary")
            and a.clue_ladder
        ]
        artifact = min(eligible, key=lambda a: rank(a.id), default=None)
        if publications:
            pin = min(publications, key=lambda r: rank(r.artifact_id))
            track_rows = [r for r in publications if r.track == pin.track]
            policy = db.get(TrackAssignment, pin.track)
            if policy:
                pin = next((r for r in track_rows if r.artifact_id == policy.artifact_id), pin)
            artifact = curated.target(pin)
        elif body.theme == "history":
            artifact = None
        if artifact is None:
            fail_turn(db, turn, "VALIDATION_ERROR")
            raise APIError(422, "VALIDATION_ERROR", "This track has no published reading")
    else:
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
    run = None
    probe = None
    if study:
        pinned_ids = [r.id for r in track_rows]
        pinned_target = pin.id if pin else None
        rules = tutoring.track_rules(db, artifact, track_rows)
        if not rules.permits(artifact.clue_ladder[0]):
            fail_turn(db, turn, "VALIDATION_ERROR")
            raise APIError(422, "VALIDATION_ERROR", "Ask the teacher to revise the opening riddle")
        run = TutorRun(settings, turn.id, {}, [], rules=rules)
        context = tutoring.artifact_context(artifact) | {"round": 1}
        tutoring.request_probe(context, artifact, 1, 3)
        result = await tutoring.execute(
            db,
            run,
            {
                "action": "opening",
                "context": context,
            },
            turn,
        )
        probe = result["questions"][0]
    row = SessionRow(
        assignment_no=assignment_no,
        multiple_sessions=multiple,
        workflow_version="learning_v1" if study else "legacy",
        id=uuid7(),
        user_id=user.id,
        artifact_id=artifact.id,
        status="active",
        round_no=1,
        max_rounds=3 if study else settings.max_rounds,
        clue_level=1,
        best_aggregate=None,
        version=1,
        theme=artifact.theme,
        fusion_round=None,
        started_at=datetime.now(UTC),
        ended_at=None,
    )
    payload = public_session(row, db)
    if pin:
        payload.current_clue = Clue(level=1, dimension="conceptual", text=artifact.clue_ladder[0])
    try:
        if study:
            db.execute(
                insert(Participant)
                .values(user_id=user.id)
                .on_conflict_do_nothing(index_elements=["user_id"])
            )
        db.add(row)
        db.flush()
        turn.session_id = row.id
        if run and probe:
            if pinned_target:
                db.add(
                    SessionCorpus(
                        session_id=row.id, target_revision=pinned_target, track_revisions=pinned_ids
                    )
                )
            snapshot = SessionRound(
                session_id=row.id,
                user_id=user.id,
                round_no=1,
                phase="opening_probes",
                photos=0,
                fusions=0,
                questions=0,
                debriefed=False,
                turn_sequence=1,
            )
            payload.learning = tutoring.public_progress(snapshot, db)
            db.add(snapshot)
            db.flush()
            db.add(LearningAction(session_id=row.id, round_no=1, turn_id=turn.id, action="opening"))
            db.flush()
            tutoring.save_trace(db, run)
            tutoring.message(db, row.id, turn.id, probe, "probe", row.started_at)
            db.add(
                Event(
                    id=uuid7(),
                    session_id=row.id,
                    user_id=user.id,
                    turn_id=turn.id,
                    type="tutoring.opened",
                    payload={"round": 1},
                    created_at=row.started_at,
                )
            )
        finish_turn(
            db, turn, status="completed", body=payload.model_dump(mode="json"), http_status=201
        )
    except IntegrityError:
        db.rollback()
        if (
            assignment_no is not None
            and multiple
            and db.scalar(
                select(SessionRow.id).where(
                    SessionRow.user_id == user.id, SessionRow.assignment_no == assignment_no
                )
            )
        ):
            if run:
                db.add_all(run.calls)
            fail_turn(db, turn, "VERSION_CONFLICT")
            raise APIError(
                409, "VERSION_CONFLICT", "Another session just started. Try again.", retryable=True
            ) from None
        active = db.scalar(active_owner)
        if multiple or active is None:
            raise
        if run:
            db.add_all(run.calls)
        return _reject_active(db, turn, active)
    return payload


@router.get("/v1/sessions/active", response_model=SessionBody)
def active_session(
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
) -> SessionBody:
    """Return the open session, or 404 when none is open."""
    row = db.scalar(
        select(SessionRow)
        .where(
            SessionRow.user_id == user.id,
            SessionRow.status == "active",
            SessionRow.deleted_at.is_(None),
        )
        .order_by(SessionRow.started_at.desc(), SessionRow.id.desc())
        .limit(1)
    )
    if row is None:
        raise APIError(404, "VALIDATION_ERROR", "No session is open")
    return public_session(row, db)


@router.get("/v1/sessions", response_model=list[SessionSummary])
def list_sessions(
    user: Annotated[User, Depends(require_user)], db: Annotated[Session, Depends(get_db)]
) -> list[SessionSummary]:
    """List this learner's learning sessions, newest first."""
    rows = db.scalars(
        select(SessionRow)
        .where(
            SessionRow.user_id == user.id,
            SessionRow.deleted_at.is_(None),
            SessionRow.workflow_version == "learning_v1",
        )
        .order_by(SessionRow.started_at.desc(), SessionRow.id.desc())
    )
    return [SessionSummary.model_validate(row, from_attributes=True) for row in rows]


@router.patch("/v1/sessions/{id}", response_model=SessionSummary)
def rename_session(
    id: str,
    body: SessionRename,
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
) -> SessionSummary:
    """Rename a learning session."""
    row = _require_owned(db, user, id)
    if row.workflow_version != "learning_v1":
        raise APIError(422, "VALIDATION_ERROR", "Choose a learning session")
    row.title = body.title
    db.commit()
    return SessionSummary.model_validate(row, from_attributes=True)


@router.delete("/v1/sessions/{id}", status_code=204)
def delete_session(
    id: str, user: Annotated[User, Depends(require_user)], db: Annotated[Session, Depends(get_db)]
) -> Response:
    """Remove a learning session and its discoveries from the learner's workspace."""
    row = _require_owned(db, user, id)
    if row.workflow_version != "learning_v1":
        raise APIError(422, "VALIDATION_ERROR", "Choose a learning session")
    now = datetime.now(UTC)
    row.deleted_at = now
    row.ended_at = row.ended_at or now
    row.status = "ended"
    db.execute(
        update(Item)
        .where(
            Item.owner_id == user.id,
            Item.id.in_(select(Discovery.item_id).where(Discovery.session_id == id)),
        )
        .values(discarded_at=now)
    )
    db.commit()
    return Response(status_code=204)


@router.get("/v1/sessions/{id}", response_model=SessionBody)
def read_session(
    id: str,
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
) -> SessionBody:
    """Return one session owned by the signed-in learner."""
    return public_session(_require_owned(db, user, id), db)


@router.get("/v1/artifacts/{id}/image")
def artifact_image(
    id: str,
    db: Annotated[Session, Depends(get_db)],
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
    ],
) -> Response:
    """Return the published picture for an artifact."""
    revision = db.get(CorpusRevision, id)
    draft = db.get(Artifact, id) if revision is None else None
    if revision or (
        draft
        and (
            draft.theme == "history"
            or draft.reveal.get("reading_text")
            or db.get(CorpusPublication, id)
        )
    ):
        db.rollback()
        user = require_user(db, credentials)
        if user.role != "admin":
            revealed = db.scalar(
                select(FinalSubmission.session_id)
                .join(SessionCorpus, SessionCorpus.session_id == FinalSubmission.session_id)
                .join(SessionRow, SessionRow.id == SessionCorpus.session_id)
                .where(SessionCorpus.target_revision == id, SessionRow.user_id == user.id)
                .limit(1)
            )
            if not revealed:
                raise APIError(404, "VALIDATION_ERROR", "That picture was not found")
    db.rollback()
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
    """End the session and return the reveal."""
    digest = request_hash({"action": "end", "session_id": id})
    turn, replay = claim_turn(
        db, user_id=user.id, session_id=id, key=idempotency_key, kind="chat", digest=digest
    )
    if replay is not None and int(replay["http_status"]) == 200:
        response.headers["Idempotent-Replay"] = "true"
        return Reveal.model_validate(replay["body"])
    game = _require_owned(db, user, id)
    if game.workflow_version == "learning_v1":
        selected = db.get(FinalSubmission, id)
        if selected is None:
            fail_turn(db, turn, "VALIDATION_ERROR")
            raise APIError(409, "VALIDATION_ERROR", "Submit a final item after round three")
        submitted = db.get_one(Turn, selected.turn_id)
        assert submitted.response_json is not None
        reveal = Reveal.model_validate(submitted.response_json["body"])
        finish_turn(
            db, turn, status="completed", http_status=200, body=reveal.model_dump(mode="json")
        )
        return reveal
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


@router.post("/v1/sessions/{id}/final-submission", response_model=Reveal)
async def submit_final(
    id: str,
    body: FinalSelection,
    response: Response,
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
    if_match: Annotated[str, Header(alias="If-Match")],
) -> Reveal:
    """Select a discovery after round three and reveal the assigned artifact."""
    game = _require_owned(db, user, id)
    digest = request_hash({"action": "final_submission", "session": id, "item": body.item_id})
    turn, replay = claim_turn(
        db, user_id=user.id, session_id=id, key=idempotency_key, kind="chat", digest=digest
    )
    if replay is not None:
        response.headers["Idempotent-Replay"] = "true"
        return Reveal.model_validate(replay["body"])
    try:
        require_version(game, if_match)
        snapshot = db.get(SessionRound, (id, game.round_no))
        if (
            game.workflow_version != "learning_v1"
            or not snapshot
            or snapshot.phase != "final_submission"
        ):
            raise APIError(
                409, "VALIDATION_ERROR", "Finish the third round before selecting an item"
            )
        record = db.get(Discovery, body.item_id)
        item = db.get(Item, body.item_id)
        if (
            record is None
            or record.session_id != id
            or item is None
            or item.owner_id != user.id
            or item.discarded_at
        ):
            raise APIError(403, "ITEM_NOT_OWNED", "Choose an item from this session")
        artifact = db.get_one(Artifact, game.artifact_id)
        reveal = build_reveal(db, game, artifact)
        cards, selected, _ = tutoring.inventory_evidence(db, game, item.id)
        context, _ = tutoring.conversation_context(
            db, curated.assigned(db, id, artifact), snapshot, cards, ""
        )
        context["path"] = cards
        settings = get_settings()
        run = TutorRun(settings, turn.id, {}, [], attachment=selected)
        level = snapshot.level
        turn_id, owner, item_id = turn.id, user.id, item.id
    except APIError as exc:
        fail_turn(db, turn, exc.code)
        raise
    result = await tutoring.execute(
        db, run, {"action": "reveal", "context": context, "level": level}, turn
    )
    try:
        game = db.get_one(SessionRow, id)
        require_version(game, if_match)
        snapshot = db.get_one(SessionRound, (id, game.round_no))
        question = result["reflection_text"]
        if not question or snapshot.phase != "final_submission":
            raise APIError(409, "VERSION_CONFLICT", "The session moved on")
        reveal.submitted_item_id, reveal.reflection_prompt = item_id, question
        now = datetime.now(UTC)
        game.status, game.ended_at, game.version = "ended", now, game.version + 1
        db.flush()
        db.add(
            LearningAction(turn_id=turn_id, session_id=id, round_no=3, action="final_submission")
        )
        tutoring.save_trace(db, run)
        snapshot.phase = "revealed"
        snapshot.turn_sequence += 1
        db.add_all(
            [
                FinalSubmission(session_id=id, item_id=item_id, turn_id=turn_id),
                Event(
                    id=uuid7(),
                    user_id=owner,
                    session_id=id,
                    turn_id=turn_id,
                    type="final.submitted",
                    payload={"item_id": item_id, "sequence": snapshot.turn_sequence},
                    created_at=now,
                ),
                Message(
                    id=uuid7(),
                    session_id=id,
                    turn_id=turn_id,
                    role="agent",
                    agent="tutor",
                    entry_type="reflection",
                    text=question,
                    attachment_item_id=item_id,
                    created_at=now,
                ),
            ]
        )
        finish_turn(
            db, turn, status="completed", http_status=200, body=reveal.model_dump(mode="json")
        )
        return reveal
    except APIError as exc:
        db.rollback()
        db.add_all(run.calls)
        fail_turn(db, turn, exc.code)
        raise
    except Exception:
        db.rollback()
        db.add_all(run.calls)
        fail_turn(db, turn, "VERSION_CONFLICT")
        raise
