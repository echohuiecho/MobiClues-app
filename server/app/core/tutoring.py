"""Load tutoring evidence from Supabase and commit a version-guarded learning exchange."""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.tutoring import Diagnosis, TutorRun, TutorState
from app.api.errors import APIError
from app.api.inventory import discovery_item
from app.api.schemas import Attachment, ChatRequest, LearningState, Message, MessageList
from app.config import Settings
from app.core import curated
from app.core.budget import spent_today
from app.core.idempotency import fail_turn
from app.core.ids import uuid7
from app.core.learning_rounds import LearningProgress
from app.db.models import (
    AgentDecision,
    Artifact,
    Assessment,
    Clue,
    CorpusRevision,
    Discovery,
    Event,
    Item,
    ItemScore,
    LearningAction,
    SessionCorpus,
    SessionRound,
    Turn,
)
from app.db.models import Message as MessageRow
from app.db.models import Session as Game
from app.safety.leak import leaks_name
from app.storage.blobs import get_blob
from app.storage.store import StorageError, get_blob_store


def public_progress(row: SessionRound) -> LearningState:
    progress = row.progress()
    try:
        progress.close_round(progress.level or "NO_KNOWLEDGE")
        can_close = True
    except ValueError:
        can_close = False
    return LearningState(
        phase=row.phase,
        photos=row.photos,
        fusions=row.fusions,
        questions=row.questions,
        debriefed=row.debriefed,
        can_close=can_close,
    )


def track_readings(db: Session, theme: str) -> dict[str, str]:
    rows = db.scalars(
        select(Artifact)
        .where(Artifact.theme == theme, Artifact.status == "published")
        .order_by(Artifact.id)
    )
    return {
        f"{a.id}@{a.corpus_version}": str(a.reveal["summary"])
        for a in rows
        if a.sources and a.reveal.get("summary")
    }


def safe_text(text: str, artifact: Artifact) -> str:
    aliases = [artifact.id, artifact.name_zh_hant, *artifact.aliases]
    if (
        text.strip()
        and not any(
            label in text.upper() for label in ("NO_KNOWLEDGE", "SOME_KNOWLEDGE", "KNOWLEDGEABLE")
        )
        and not leaks_name(text, artifact.name_en, aliases)
    ):
        return text
    for fallback in ("Which feature supports your idea?", "What would you try next?"):
        if not leaks_name(fallback, artifact.name_en, aliases):
            return fallback
    raise APIError(502, "AI_UNAVAILABLE", "The tutor could not produce a safe reply")


def save_trace(db: Session, run: TutorRun) -> None:
    db.add_all(run.calls)
    db.flush()
    db.add_all(run.decisions)


def message(
    db: Session,
    game: str,
    turn: str,
    text: str,
    entry: str,
    time: datetime,
    *,
    learner: bool = False,
    peer: int | None = None,
    item_id: str | None = None,
) -> Message:
    public = Message(
        id=uuid7(),
        role="user" if learner else "agent",
        agent=None if learner else "tutor",
        text=text,
        created_at=time,
        entry_type=entry,
        peer_number=peer,
        attachment=Attachment(type="item", item_id=item_id) if item_id else None,
    )
    db.add(
        MessageRow(
            id=public.id,
            session_id=game,
            turn_id=turn,
            role=public.role,
            agent=public.agent,
            text=text,
            created_at=time,
            entry_type=entry,
            peer_number=peer,
            attachment_item_id=item_id,
        )
    )
    return public


async def execute(db: Session, run: TutorRun, state: TutorState, turn: Turn) -> TutorState:
    run.remaining_budget = run.settings.daily_usd_cap - spent_today(db)
    db.rollback()
    try:
        return await run.execute(state)
    except APIError as exc:
        db.add_all(run.calls)
        fail_turn(db, turn, exc.code)
        raise
    except Exception as exc:
        db.add_all(run.calls)
        fail_turn(db, turn, "AI_UNAVAILABLE")
        raise APIError(
            502, "AI_UNAVAILABLE", "The tutor could not finish this turn", retryable=True
        ) from exc


def learning_action(
    db: Session, snapshot: SessionRound, body: ChatRequest
) -> tuple[str, str | None, LearningProgress]:
    game_id = snapshot.session_id
    progress = snapshot.progress()
    action: str = body.action or (
        "probe_answer"
        if progress.phase == "opening_probes"
        else "item_discussion"
        if body.item_id
        else "question"
    )
    if not body.text.strip():
        raise APIError(422, "VALIDATION_ERROR", "Write a message for the tutor")
    if action == "probe_answer":
        if progress.phase != "opening_probes" or body.item_id or body.peers or body.reflection:
            raise APIError(409, "VALIDATION_ERROR", "Answer the opening questions first")
    elif progress.phase != "discovery":
        raise APIError(409, "VALIDATION_ERROR", "This action requires an open discovery round")
    item_id = body.item_id
    if action == "debrief":
        latest = db.scalar(
            select(Discovery).where(
                Discovery.session_id == game_id, Discovery.clue_id == snapshot.latest_clue_id
            )
        )
        if latest is None or (item_id and latest.item_id != item_id):
            raise APIError(409, "VALIDATION_ERROR", "Debrief the latest discovery")
        item_id = latest.item_id
    if action == "item_discussion" and not item_id:
        raise APIError(422, "VALIDATION_ERROR", "Attach a discovery from this expedition")
    if action == "close_round" and (item_id or body.peers or body.reflection):
        raise APIError(422, "VALIDATION_ERROR", "Use the debrief for attachments and opt-ins")
    try:
        if action == "close_round":
            progress.close_round(progress.level or "NO_KNOWLEDGE")
        if action == "question":
            progress = progress.ask_question()
        if action == "debrief":
            progress = progress.debrief()
    except ValueError as exc:
        raise APIError(409, "VALIDATION_ERROR", str(exc)) from exc
    return action, item_id, progress


def inventory_evidence(
    db: Session, game: Game, item_id: str | None
) -> tuple[list[dict[str, Any]], str | None, str | None]:
    game_id = game.id
    attachment, sha = None, None
    cards = []
    evidence_rows = db.execute(
        select(Discovery, Item, ItemScore, Clue)
        .join(Item, Item.id == Discovery.item_id)
        .join(ItemScore, ItemScore.id == Discovery.score_id)
        .join(Clue, Clue.id == Discovery.clue_id)
        .where(
            Discovery.session_id == game_id,
            Item.owner_id == game.user_id,
            Item.discarded_at.is_(None),
        )
        .order_by(Item.created_at, Item.id)
    )
    for record, item, score, clue in evidence_rows:
        card = discovery_item(item, record, score, clue)
        cards.append(card.model_dump(mode="json", exclude_none=True))
        if item_id == item.id:
            attachment = card.model_dump_json(exclude_none=True)
            sha = item.image_sha256
    if item_id and attachment is None:
        raise APIError(403, "ITEM_NOT_OWNED", "Choose an item from this expedition")
    return cards, attachment, sha


def record_assessment(
    db: Session,
    game: Game,
    snapshot: SessionRound,
    action: str,
    turn_id: str,
    diagnosis: Diagnosis,
    ids: dict[str, Any],
    now: datetime,
) -> None:
    progress = snapshot.progress()
    game_id, owner, round_no = game.id, game.user_id, snapshot.round_no
    db.add(Assessment(turn_id=turn_id, **diagnosis.model_dump(), evidence=ids))
    snapshot.assessment_turn_id, snapshot.level = turn_id, diagnosis.level
    if action == "probe_answer":
        snapshot.phase = progress.diagnose(2, diagnosis.level).phase
    else:
        advanced = progress.close_round(diagnosis.level)
        snapshot.closed_at = now
        if advanced.round_no != round_no:
            game.round_no = advanced.round_no
            db.add(
                SessionRound(
                    session_id=game_id,
                    user_id=owner,
                    round_no=advanced.round_no,
                    level=advanced.level,
                    phase=advanced.phase,
                    assessment_turn_id=turn_id,
                )
            )
        else:
            snapshot.phase = advanced.phase


async def learning_chat(
    db: Session, settings: Settings, game: Game, turn: Turn, body: ChatRequest
) -> MessageList:
    game_id, version, round_no, turn_id = game.id, game.version, game.round_no, turn.id
    if game.status != "active" or (
        body.session_version is not None and body.session_version != version
    ):
        raise APIError(409, "VERSION_CONFLICT", "Refresh the expedition before continuing")
    snapshot = db.get_one(SessionRound, (game_id, round_no))
    action, item_id, progress = learning_action(db, snapshot, body)
    cards, attachment, sha = inventory_evidence(db, game, item_id)
    artifact = db.get_one(Artifact, game.artifact_id)
    pin = db.get(SessionCorpus, game_id)
    rows = []
    if pin:
        artifact = curated.target(db.get_one(CorpusRevision, pin.target_revision))
        rows = list(
            db.scalars(
                select(CorpusRevision)
                .where(CorpusRevision.id.in_(pin.track_revisions))
                .order_by(CorpusRevision.artifact_id)
            )
        )
    readings = curated.readings(rows) if pin else track_readings(db, artifact.theme)
    owner = game.user_id
    recent = list(
        reversed(
            db.scalars(
                select(MessageRow)
                .where(MessageRow.session_id == game_id)
                .order_by(MessageRow.created_at.desc(), MessageRow.id.desc())
                .limit(30)
            ).all()
        )
    )
    prior = db.get(Assessment, snapshot.assessment_turn_id) if snapshot.assessment_turn_id else None
    context: dict[str, Any] = {
        "track": artifact.theme,
        "round": round_no,
        "text": body.text,
        "dialogue": [{"role": m.role, "type": m.entry_type, "text": m.text} for m in recent],
        "inventory": cards,
        "prior_rationale": prior.rationale if prior else None,
        "misconceptions": prior.misconceptions if prior else [],
        "riddle": artifact.clue_ladder[0],
    }
    ids = {
        "message_ids": [m.id for m in recent],
        "item_ids": [card["id"] for card in cards],
        "learner_turn_id": turn_id,
    }
    decisions = (
        select(AgentDecision)
        .join(LearningAction, LearningAction.turn_id == AgentDecision.turn_id)
        .where(LearningAction.session_id == game_id)
    )
    recent_answers = db.scalars(
        decisions.where(AgentDecision.node == "answer").order_by(AgentDecision.id.desc()).limit(10)
    )
    previous = next(
        (decision.evidence_ids for decision in recent_answers if decision.evidence_ids), []
    )
    run = TutorRun(
        settings,
        turn_id,
        readings,
        previous,
        attachment,
        retrieval=curated.retriever(settings, rows) if rows else None,
    )
    graph_action: str = action
    followup: str | None = None
    if action == "probe_answer":
        first_answer = db.scalar(
            select(LearningAction.turn_id).where(
                LearningAction.session_id == game_id, LearningAction.action == "probe_answer"
            )
        )
        opening = db.scalar(decisions.where(AgentDecision.node == "opening"))
        if opening is None:
            # A revision-008/009 opening snapshot may predate stored probes.
            graph_action = "opening"
            action = "opening"
        elif first_answer is None:
            followup = str(opening.output["questions"][1])
        else:
            graph_action = "diagnose"
    state: TutorState = {
        "action": graph_action,
        "context": context,
        "level": progress.level,
        "peers": body.peers,
        "reflection": body.reflection,
    }
    db.rollback()
    if sha:
        try:
            run.picture = get_blob(get_blob_store(), sha)
        except (OSError, StorageError) as exc:
            raise APIError(
                503, "AI_UNAVAILABLE", "The attached image could not be loaded", retryable=True
            ) from exc
        if run.picture is None:
            raise APIError(503, "AI_UNAVAILABLE", "The attached image could not be loaded")
    result = await execute(db, run, state, turn) if followup is None else state
    try:
        game = db.get_one(Game, game_id)
        if game.version != version or game.status != "active":
            raise APIError(409, "VERSION_CONFLICT", "The expedition moved on")
        snapshot = db.get_one(SessionRound, (game_id, round_no))
        artifact = curated.assigned(db, game_id, db.get_one(Artifact, game.artifact_id))
        turn = db.get_one(Turn, turn_id)
        game.version += 1
        db.add(
            LearningAction(turn_id=turn_id, session_id=game_id, round_no=round_no, action=action)
        )
        db.flush()
        save_trace(db, run)
        now = datetime.now(UTC)
        outputs = [
            message(db, game_id, turn_id, body.text, action, now, learner=True, item_id=item_id)
        ]

        def emit(text: str, entry: str, peer: int | None = None) -> None:
            outputs.append(
                message(
                    db,
                    game_id,
                    turn_id,
                    safe_text(text, artifact),
                    entry,
                    now + timedelta(microseconds=len(outputs)),
                    peer=peer,
                )
            )

        snapshot.turn_sequence += 1
        snapshot.questions, snapshot.debriefed = progress.questions, progress.debriefed
        if "diagnosis" in result:
            record_assessment(
                db,
                game,
                snapshot,
                action,
                turn_id,
                Diagnosis.model_validate(result["diagnosis"]),
                ids,
                now,
            )
        if graph_action == "opening":
            emit(result["questions"][0], "probe")
        elif followup:
            emit(followup, "probe")
        elif action == "close_round":
            emit(
                "Choose your final discovery."
                if round_no == 3
                else "What will you try in the next round?",
                "round_closed",
            )
        else:
            emit(result["reply"], "debrief" if action == "debrief" else "answer")
            for number, perspective in enumerate(result.get("perspectives", []), 1):
                emit(perspective, "simulated_peer", number)
            if result.get("reflection_text"):
                emit(result["reflection_text"], "reflection")
        db.add(
            Event(
                id=uuid7(),
                session_id=game_id,
                user_id=owner,
                turn_id=turn_id,
                type="tutoring.completed",
                payload={"action": action, "round": round_no},
                created_at=now,
            )
        )
        response = MessageList(messages=outputs)
        turn.status, turn.completed_at = "completed", now
        turn.response_json = {"http_status": 200, "body": response.model_dump(mode="json")}
        db.commit()
        return response
    except Exception:
        db.rollback()
        db.add_all(run.calls)
        fail_turn(db, turn, "TUTORING_CONFLICT")
        raise
