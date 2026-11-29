"""Score an item the learner already owns. No new image is stored."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.agents.assessor import (
    apply_similarity,
    counted_card,
    evidence_for,
    samples_for,
    score_stable,
    summarise,
    target_for,
)
from app.agents.schemas import ImageAssessment, TutorReply
from app.agents.tutor import write_clue
from app.api.errors import APIError
from app.api.schemas import Clue, Item, Message, Score, TurnResult, score_parts_from
from app.api.sessions import public_session
from app.config import Settings
from app.core.fusion import _row_description
from app.core.identity_score import capture_wins, tier_for_capture
from app.core.ids import uuid7
from app.core.orchestrator import CaptureDraft, _insert_calls, _record
from app.core.versions import require_version
from app.db.models import Artifact, Event, ItemScore, Turn
from app.db.models import Clue as ClueRow
from app.db.models import Item as ItemRow
from app.db.models import Message as MessageRow
from app.db.models import Session as SessionRow
from app.providers.registry import llm_for
from app.safety.leak import choose_clue


async def evaluate_turn(
    db: Session,
    *,
    settings: Settings,
    turn: Turn,
    session: SessionRow,
    match: str,
    item: ItemRow,
    note: str | None,
) -> TurnResult:
    require_version(session, match)
    if item.owner_id != turn.user_id or item.discarded_at is not None:
        raise APIError(403, "ITEM_NOT_OWNED", "That item isn't in your inventory")
    expected = session.version
    artifact = db.get(Artifact, session.artifact_id)
    if artifact is None:
        raise APIError(500, "INTERNAL", "The hidden artifact is missing")
    profile = str(artifact.profile)
    ladder = list(artifact.clue_ladder)
    name = artifact.name_en
    aliases = list(artifact.aliases)
    target = target_for(name, artifact.name_zh_hant, aliases, artifact.profile)
    artifact_id = artifact.id
    level = session.clue_level
    db.commit()
    started = time.perf_counter()
    draft = CaptureDraft()
    described = _row_description(item)
    llm = llm_for(settings, "assessor")
    assessment, _samples = await score_stable(
        llm,
        item=described,
        profile=profile,
        image=None,
        temperature=settings.temperatures["assessor"],
        timeout_s=settings.text_timeout_s,
        samples=samples_for(settings.provider("assessor"), settings.assessor_samples),
        extra_samples=settings.assessor_extra_samples,
        spread_limit=settings.assessor_spread,
    )
    if not isinstance(assessment, ImageAssessment):
        raise APIError(502, "AI_UNAVAILABLE", "The assessor could not answer")
    assessment, similarity = apply_similarity(
        assessment, described, target, settings.scoring.similarity
    )
    card, index = counted_card(assessment)
    stored = evidence_for(assessment, index) | {"similarity": similarity}
    _record(
        draft,
        agent="assessor",
        provider=settings.provider("assessor"),
        result=card,
        prompt=settings.prompts["assessor"],
        temperature=0,
    )
    aggregate, natural_tier = summarise(card)
    won = capture_wins(
        aggregate,
        threshold=settings.near_miss_aggregate,
        certain=settings.certain_aggregate,
        title=described.title,
        name=name,
        aliases=[artifact.name_zh_hant, *aliases],
    )
    tier = tier_for_capture(natural_tier, titles=[described.title], hidden_id=artifact_id, won=won)
    ask = aggregate >= settings.near_miss_aggregate
    tutored = await write_clue(
        llm,
        ladder=ladder,
        level=level,
        card=card,
        ask_question=ask,
        timeout_s=settings.text_timeout_s,
    )
    reply = tutored.value
    if not isinstance(reply, TutorReply):
        raise APIError(502, "AI_UNAVAILABLE", "The tutor could not answer")
    clue_text, passed = choose_clue(reply.text, ladder[level - 1], name, aliases)
    fresh = db.get(SessionRow, session.id)
    if fresh is None or fresh.version != expected:
        raise APIError(409, "VERSION_CONFLICT", "The expedition moved on")
    now = datetime.now(UTC)
    db.add(
        ItemScore(
            id=uuid7(),
            item_id=item.id,
            artifact_id=artifact_id,
            session_id=fresh.id,
            conceptual=card.conceptual.score,
            cultural=card.cultural.score,
            visual=card.visual.score,
            aggregate=aggregate,
            tier=tier,
            evidence=stored,
            samples=[],
            prompt_version=settings.prompts["assessor"],
            model_id="mock-text",
            turn_id=turn.id,
            scored_at=now,
        )
    )
    db.add(
        ClueRow(
            id=uuid7(),
            session_id=fresh.id,
            turn_id=turn.id,
            level=level,
            dimension="conceptual",
            text=clue_text,
            leak_check_passed=passed,
        )
    )
    messages: list[Message] = []
    if note:
        messages.append(
            Message(
                id=uuid7(),
                role="user",
                agent=None,
                text=note,
                attachment=None,
                created_at=now,
            )
        )
    messages.append(
        Message(
            id=uuid7(),
            role="agent",
            agent="tutor",
            text=clue_text,
            attachment=None,
            created_at=now + timedelta(seconds=1),
        )
    )
    for message in messages:
        db.add(
            MessageRow(
                id=message.id,
                session_id=fresh.id,
                turn_id=turn.id,
                role=message.role,
                agent=message.agent,
                text=message.text,
                attachment_item_id=item.id if message.role == "user" else None,
                created_at=message.created_at,
            )
        )
    db.add(
        Event(
            id=uuid7(),
            session_id=fresh.id,
            user_id=turn.user_id,
            turn_id=turn.id,
            type="turn.completed",
            payload={"kind": "evaluate"},
            created_at=now,
        )
    )
    fresh.round_no += 1
    fresh.version += 1
    if not ask:
        fresh.clue_level = min(5, fresh.clue_level + 1)
    fresh.best_aggregate = max(fresh.best_aggregate or aggregate, aggregate)
    if won:
        fresh.status = "won"
        fresh.ended_at = now
    _insert_calls(db, turn.id, draft)
    public = TurnResult(
        turn_id=turn.id,
        session=public_session(fresh, db),
        item=Item(
            id=item.id,
            title=item.title,
            origin=item.origin,  # type: ignore[arg-type]
            description=described.description,
            markings=described.markings,
            materials=described.materials,
            image_url=f"/v1/items/{item.id}/image",
            parents=None,
            score=Score(
                conceptual=card.conceptual.score,
                cultural=card.cultural.score,
                visual=card.visual.score,
                aggregate=aggregate,
                tier=tier,  # type: ignore[arg-type]
            ),
            score_parts=score_parts_from(stored),
        ),
        clue=Clue(level=level, dimension="conceptual", text=clue_text),
        messages=messages,
        timings_ms={"total": int((time.perf_counter() - started) * 1000)},
    )
    turn.status = "completed"
    turn.response_json = {"http_status": 200, "body": public.model_dump(mode="json")}
    turn.completed_at = now
    db.commit()
    return public
