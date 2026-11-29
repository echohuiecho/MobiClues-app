"""Fusion turn. Parents stay in the inventory; the new item records both."""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.alchemist import fuse_concept
from app.agents.assessor import (
    apply_similarity,
    counted_card,
    evidence_for,
    samples_for,
    score_stable,
    summarise,
    target_for,
)
from app.agents.schemas import FusionConcept, ImageAssessment, ItemDescription, TutorReply
from app.agents.tutor import write_clue
from app.api.errors import APIError
from app.api.schemas import Attachment, Clue, Item, Message, Score, TurnResult, score_parts_from
from app.api.sessions import public_session
from app.config import Settings
from app.core.identity_score import capture_wins, tier_for_capture
from app.core.ids import uuid7
from app.core.orchestrator import CaptureDraft, EmptyFinder, _fault, _insert_calls, _record
from app.core.versions import require_version
from app.db.models import Artifact, Event, InventorySnapshot, ItemScore, Turn
from app.db.models import Clue as ClueRow
from app.db.models import Item as ItemRow
from app.db.models import Message as MessageRow
from app.db.models import Session as SessionRow
from app.providers.registry import image_for, llm_for
from app.safety.faces import FaceFinder
from app.safety.generated import render_without_faces
from app.safety.leak import choose_clue
from app.storage.blobs import put_blob
from app.storage.store import get_blob_store


def _as_description(concept: FusionConcept) -> ItemDescription:
    description = concept.description
    if len(description) < 120:
        description = f"{description} {'A combined household object.' * 4}"
    return ItemDescription(
        subject_type="object",
        contains_person=False,
        unsafe=False,
        title=concept.title[:60],
        materials=concept.materials,
        markings=[],
        visible_text=[],
        visual_features=["combined"],
        likely_function=concept.rationale[:180] or "a combined use",
        description=description[:600],
    )


async def fusion_turn(
    db: Session,
    *,
    settings: Settings,
    turn: Turn,
    session: SessionRow,
    match: str,
    left: ItemRow,
    right: ItemRow,
    finder: FaceFinder | None = None,
    fault: dict[str, str | None] | None = None,
) -> TurnResult:
    fault = fault or {}
    finder = finder or EmptyFinder()
    require_version(session, match)
    if left.id == right.id:
        raise APIError(422, "SAME_ITEM", "Choose two different items")
    if left.owner_id != turn.user_id or right.owner_id != turn.user_id:
        raise APIError(403, "ITEM_NOT_OWNED", "That item isn't in your inventory")
    if left.discarded_at is not None or right.discarded_at is not None:
        raise APIError(403, "ITEM_NOT_OWNED", "That item isn't in your inventory")
    if session.fusion_round == session.round_no:
        raise APIError(429, "FUSION_LIMIT", "You've already fused this round")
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
    provider_name = settings.provider("alchemist")
    llm = llm_for(settings, "alchemist")
    left_desc = _row_description(left)
    right_desc = _row_description(right)
    concept_result = await fuse_concept(
        llm,
        left_desc,
        right_desc,
        temperature=settings.temperatures["alchemist"],
        timeout_s=settings.text_timeout_s,
    )
    _record(
        draft,
        agent="alchemist",
        provider=provider_name,
        result=concept_result,
        prompt="v1",
        temperature=settings.temperatures["alchemist"],
    )
    concept = concept_result.value
    if not isinstance(concept, FusionConcept):
        raise APIError(502, "AI_UNAVAILABLE", "The alchemist could not answer")
    described = _as_description(concept)
    image = await render_without_faces(
        image_for(settings),
        finder,
        prompt=concept.image_prompt,
        title=concept.title,
        threshold=settings.face_score_threshold,
        timeout_s=settings.image_timeout_s,
    )
    assessment, _samples = await score_stable(
        llm,
        item=described,
        profile=profile,
        image=image,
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
    _fault(fault, "after_score")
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
    sha = await asyncio.to_thread(put_blob, get_blob_store(), image)
    fresh = db.get(SessionRow, session.id)
    if fresh is None or fresh.version != expected:
        db.rollback()
        raise APIError(409, "VERSION_CONFLICT", "The expedition moved on")
    now = datetime.now(UTC)
    item_id = uuid7()
    db.add(
        ItemRow(
            id=item_id,
            owner_id=turn.user_id,
            origin="fusion",
            title=described.title,
            description=described.description,
            markings=[],
            materials=described.materials,
            visual_features=described.visual_features,
            image_sha256=sha,
            parent_a_id=left.id,
            parent_b_id=right.id,
            created_turn_id=turn.id,
            created_at=now,
        )
    )
    db.add(
        ItemScore(
            id=uuid7(),
            item_id=item_id,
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
    messages = [
        Message(
            id=uuid7(),
            role="agent",
            agent="alchemist",
            text=f"Combining your two objects into {described.title}.",
            attachment=Attachment(type="item", item_id=item_id),
            created_at=now,
        ),
        Message(
            id=uuid7(),
            role="agent",
            agent="tutor",
            text=clue_text,
            attachment=None,
            created_at=now + timedelta(seconds=1),
        ),
    ]
    for message in messages:
        db.add(
            MessageRow(
                id=message.id,
                session_id=fresh.id,
                turn_id=turn.id,
                role=message.role,
                agent=message.agent,
                text=message.text,
                attachment_item_id=item_id if message.agent == "alchemist" else None,
                created_at=message.created_at,
            )
        )
    owned = list(
        db.scalars(
            select(ItemRow.id).where(
                ItemRow.owner_id == turn.user_id, ItemRow.discarded_at.is_(None)
            )
        ).all()
    )
    db.add(
        InventorySnapshot(
            id=uuid7(),
            user_id=turn.user_id,
            session_id=fresh.id,
            turn_id=turn.id,
            item_ids=[*owned, item_id],
        )
    )
    db.add(
        Event(
            id=uuid7(),
            session_id=fresh.id,
            user_id=turn.user_id,
            turn_id=turn.id,
            type="turn.completed",
            payload={"kind": "fusion"},
            created_at=now,
        )
    )
    fresh.fusion_round = fresh.round_no
    fresh.round_no += 1
    fresh.version += 1
    if fresh.round_no > fresh.max_rounds:
        fresh.status = "ended"
        fresh.ended_at = now
    if not ask:
        fresh.clue_level = min(5, fresh.clue_level + 1)
    fresh.best_aggregate = max(fresh.best_aggregate or aggregate, aggregate)
    if won:
        fresh.status = "won"
        fresh.ended_at = now
    _insert_calls(db, turn.id, draft)
    timings = {"total": int((time.perf_counter() - started) * 1000)}
    public = TurnResult(
        turn_id=turn.id,
        session=public_session(fresh, db),
        item=Item(
            id=item_id,
            title=described.title,
            origin="fusion",
            description=described.description,
            markings=[],
            materials=described.materials,
            image_url=f"/v1/items/{item_id}/image",
            parents=[left.id, right.id],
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
        timings_ms=timings,
    )
    turn.status = "completed"
    turn.response_json = {"http_status": 200, "body": public.model_dump(mode="json")}
    turn.timings_ms = timings
    turn.completed_at = now
    db.commit()
    return public


def _row_description(row: ItemRow) -> ItemDescription:
    filler = "Household object. " * 6
    description = row.description if len(row.description) >= 120 else f"{row.description} {filler}"
    return ItemDescription(
        subject_type="object",
        contains_person=False,
        unsafe=False,
        title=row.title[:60],
        materials=list(row.materials or []),
        markings=list(row.markings or []),
        visible_text=[],
        visual_features=list(row.visual_features or []),
        likely_function="household use",
        description=description[:600],
    )
