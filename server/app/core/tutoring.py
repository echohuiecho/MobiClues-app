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
from app.core.pedagogy import LEVELS, DisclosureRules, guide_for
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
from app.safety.photo_advice import repeats_sensitive_suggestion
from app.storage.blobs import get_blob
from app.storage.store import StorageError, get_blob_store


def public_progress(row: SessionRound, db: Session | None = None) -> LearningState:
    progress = row.progress()
    try:
        progress.close_round(progress.level or "NO_KNOWLEDGE")
        can_close = True
    except ValueError:
        can_close = False
    planned_pair = None
    if row.round_no == 2 and db is not None and row.assessment_turn_id:
        assessment = db.get(Assessment, row.assessment_turn_id)
        if assessment:
            planned_pair = assessment.evidence.get("planned_pair_ids")
    return LearningState(
        planned_pair_ids=planned_pair,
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


def track_rules(db: Session, artifact: Artifact, rows: list[CorpusRevision]) -> DisclosureRules:
    targets = (
        [curated.target(row) for row in rows]
        if rows
        else list(
            db.scalars(
                select(Artifact).where(
                    Artifact.theme == artifact.theme, Artifact.status == "published"
                )
            )
        )
    )
    return DisclosureRules.for_track([artifact, *targets])


def session_targets(db: Session, game: Game) -> tuple[Artifact, list[CorpusRevision]]:
    pin = db.get(SessionCorpus, game.id)
    if not pin:
        return db.get_one(Artifact, game.artifact_id), []
    rows = list(
        db.scalars(
            select(CorpusRevision)
            .where(CorpusRevision.id.in_(pin.track_revisions))
            .order_by(CorpusRevision.artifact_id)
        )
    )
    return curated.target(db.get_one(CorpusRevision, pin.target_revision)), rows


def protect_history(
    artifact: Artifact, rules: DisclosureRules, dialogue: list[dict[str, Any]]
) -> None:
    """Mask old disclosures when reading active chats, preserving the original study records."""
    previous = artifact.clue_ladder[0]
    learner = ""
    probe_no = 0
    for line in dialogue:
        if line["role"] != "agent":
            learner = line["text"]
            continue
        is_probe = line["type"] == "probe"
        if not rules.permits(line["text"], previous) or repeats_sensitive_suggestion(
            line["text"], learner
        ):
            preferred = "Which detail connects your idea to the riddle?"
            if is_probe and probe_no < len(LEVELS):
                preferred = getattr(guide_for(artifact), LEVELS[probe_no])
                if repeats_sensitive_suggestion(preferred, learner):
                    preferred = "Which feature supports your idea?"
            line["text"] = rules.fallback(preferred, previous)
            line["replaced"] = True
        previous += " " + line["text"]
        if is_probe:
            probe_no += 1


def request_probe(context: dict[str, Any], artifact: Artifact, position: int, total: int) -> None:
    level = "applied" if position == total else LEVELS[position - 1]
    context["probe"] = {
        "level": level,
        "position": position,
        "total": total,
        "example": getattr(guide_for(artifact), level),
    }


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
    # The first reply to a new clue is its debrief, even after the optional
    # question allowance is spent. Preserve explicit actions and older attachments.
    implicit_review = (
        body.action is None
        and progress.phase == "discovery"
        and snapshot.latest_clue_id is not None
        and not snapshot.debriefed
    )
    if action == "debrief" or implicit_review:
        latest = db.scalar(
            select(Discovery).where(
                Discovery.session_id == game_id, Discovery.clue_id == snapshot.latest_clue_id
            )
        )
        if latest is not None and (not item_id or latest.item_id == item_id):
            action, item_id = "debrief", latest.item_id
        elif action == "debrief":
            raise APIError(409, "VALIDATION_ERROR", "Debrief the latest discovery")
    if action == "item_discussion" and not item_id:
        raise APIError(422, "VALIDATION_ERROR", "Attach a discovery from this session")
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
    cards: list[dict[str, Any]] = []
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
        details = card.model_dump(mode="json", exclude_none=True)
        previous = cards[-1]["score"]["aggregate"] if cards else None
        details["delta"] = round(score.aggregate - previous, 1) if previous is not None else None
        cards.append(details)
        if item_id == item.id:
            attachment = card.model_dump_json(exclude_none=True)
            sha = item.image_sha256
    if item_id and attachment is None:
        raise APIError(403, "ITEM_NOT_OWNED", "Choose an item from this session")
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
        snapshot.phase = progress.diagnose(ids["probe_count"], diagnosis.level).phase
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


def artifact_context(artifact: Artifact) -> dict[str, Any]:
    return {
        "track": artifact.theme,
        "riddle": artifact.clue_ladder[0],
        "artifact_title": artifact.name_en,
        "artifact_reference": artifact.reveal.get("reading_text") or artifact.reveal["summary"],
        "teaching": guide_for(artifact).teaching_context(),
        "source_revision": artifact.corpus_version,
    }


def conversation_context(
    db: Session,
    artifact: Artifact,
    snapshot: SessionRound,
    cards: list[dict[str, Any]],
    text: str,
    rules: DisclosureRules | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    recent = list(
        reversed(
            db.execute(
                select(MessageRow, LearningAction.round_no)
                .outerjoin(LearningAction, LearningAction.turn_id == MessageRow.turn_id)
                .where(MessageRow.session_id == snapshot.session_id)
                .order_by(MessageRow.created_at.desc(), MessageRow.id.desc())
            ).all()
        )
    )
    dialogue: list[dict[str, Any]] = [
        {
            "role": m.role,
            "type": m.entry_type,
            "text": m.text,
            "round": n,
            "item_id": m.attachment_item_id,
        }
        for m, n in recent
    ]
    if rules:
        protect_history(artifact, rules, dialogue)
    previous_text = " ".join(m["text"] for m in dialogue if m["role"] == "agent")
    dialogue = dialogue[-30:]
    prior = db.get(Assessment, snapshot.assessment_turn_id) if snapshot.assessment_turn_id else None
    context = artifact_context(artifact) | {
        "round": snapshot.round_no,
        "text": text,
        "dialogue": dialogue,
        "previous_text": previous_text,
        "inventory": cards,
        "prior_rationale": prior.rationale if prior else None,
        "misconceptions": prior.misconceptions if prior else [],
        "round_evidence": {
            "items": [c for c in cards if c["discovery"]["round_no"] == snapshot.round_no],
            "dialogue": [m for m in dialogue if m["round"] == snapshot.round_no],
        },
    }
    return context, {
        "message_ids": [m.id for m, _ in recent[-30:]],
        "item_ids": [c["id"] for c in cards],
    }


async def learning_chat(
    db: Session, settings: Settings, game: Game, turn: Turn, body: ChatRequest
) -> MessageList:
    game_id, version, round_no, turn_id = game.id, game.version, game.round_no, turn.id
    if game.status != "active" or (
        body.session_version is not None and body.session_version != version
    ):
        raise APIError(409, "VERSION_CONFLICT", "Refresh the session before continuing")
    snapshot = db.get_one(SessionRound, (game_id, round_no))
    action, item_id, progress = learning_action(db, snapshot, body)
    cards, attachment, sha = inventory_evidence(db, game, item_id)
    if pair := body.planned_pair_ids:
        if action != "close_round" or round_no != 1 or pair[0] == pair[1]:
            raise APIError(422, "VALIDATION_ERROR", "Plan two different objects at round one close")
        if not set(pair) <= {c["id"] for c in cards if c["origin"] == "capture"}:
            raise APIError(403, "ITEM_NOT_OWNED", "Choose photos from this session")
    artifact, rows = session_targets(db, game)
    rules = track_rules(db, artifact, rows)
    readings = curated.readings(rows) if rows else track_readings(db, artifact.theme)
    owner = game.user_id
    context, ids = conversation_context(db, artifact, snapshot, cards, body.text, rules)
    if body.planned_pair_ids:
        ids["planned_pair_ids"] = list(body.planned_pair_ids)
    ids["learner_turn_id"] = turn_id
    decisions = (
        select(AgentDecision)
        .join(LearningAction, LearningAction.turn_id == AgentDecision.turn_id)
        .where(LearningAction.session_id == game_id)
    )
    recent_turns = (
        select(Event.turn_id)
        .where(Event.session_id == game_id, Event.turn_id.is_not(None))
        .order_by(Event.sequence_no.desc())
        .limit(2)
    )
    memory = db.scalars(
        decisions.where(
            AgentDecision.turn_id.in_(recent_turns), AgentDecision.node.in_(["answer", "peers"])
        ).order_by(AgentDecision.id.desc())
    ).all()
    previous = list(
        dict.fromkeys(key for d in memory if d.node == "answer" for key in d.evidence_ids)
    )
    context["peer_misconceptions"] = [
        d.output["planted_misconception"] for d in memory if d.output.get("planted_misconception")
    ]
    run = TutorRun(
        settings,
        turn_id,
        readings,
        previous,
        attachment,
        retrieval=curated.retriever(settings, rows) if rows else None,
        rules=rules,
    )
    graph_action: str = action
    if action == "probe_answer":
        openings = list(
            db.scalars(decisions.where(AgentDecision.node == "opening").order_by(AgentDecision.id))
        )
        probes = [m for m in context["dialogue"] if m["type"] == "probe"]
        shown = [m["text"] for m in probes]
        # Older sessions stored two or three planned probes together. Keep their length,
        # replace unseen questions and assess only the wording actually displayed.
        first = openings[0].output if openings else {}
        total = first.get("total", len(first.get("questions", [])) or 3)
        if len(shown) < total:
            graph_action = "opening"
            request_probe(context, artifact, len(shown) + 1, total)
        else:
            graph_action = "diagnose"
            ids["probe_count"] = total
            evidence = [{"text": text} for text in shown]
            for opening in openings:
                start = opening.output.get("position", 1) - 1
                for i, question in enumerate(opening.output["questions"], start):
                    if (
                        i < len(shown)
                        and isinstance(question, dict)
                        and question["text"] == shown[i]
                    ):
                        evidence[i] = question
            answers = [m["text"] for m in context["dialogue"] if m["type"] == "probe_answer"] + [
                body.text
            ]
            paired = [
                question
                | {
                    "level": question.get("level", "applied" if i == total - 1 else LEVELS[i]),
                    "answer": answer,
                    "replaced": probes[i].get("replaced", False),
                }
                for i, (question, answer) in enumerate(zip(evidence, answers, strict=True))
            ]
            context["probe_evidence"] = {"questions": paired, "latest_answer": body.text}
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
    result = await execute(db, run, state, turn)
    try:
        game = db.get_one(Game, game_id)
        if game.version != version or game.status != "active":
            raise APIError(409, "VERSION_CONFLICT", "The session moved on")
        snapshot = db.get_one(SessionRound, (game_id, round_no))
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
                    text,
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
        elif action == "close_round":
            emit(
                "Choose your final discovery."
                if round_no == 3
                else "Try your planned pair and compare its clue with your prediction."
                if round_no == 1 and body.planned_pair_ids
                else "What will you try in the next round?",
                "round_closed",
            )
        else:
            emit(result["reply"], "debrief" if action == "debrief" else "answer")
            for number, perspective in enumerate(result.get("perspectives", []), 1):
                emit(perspective, "simulated_peer", number)
            if reflection := result.get("reflection_text"):
                emit(reflection, "reflection")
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
