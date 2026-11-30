"""Run a capture turn. Model calls finish before the commit transaction opens."""

from __future__ import annotations

import asyncio
import hashlib
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import NoReturn

from sqlalchemy import select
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
from app.agents.curator import describe_image
from app.agents.schemas import ImageAssessment, ItemDescription, ScoreCard, TutorReply
from app.agents.tutor import write_clue
from app.api.errors import APIError
from app.api.schemas import (
    Attachment,
    Clue,
    Item,
    Message,
    Score,
    ScorePart,
    TurnResult,
    score_parts_from,
)
from app.api.sessions import public_session
from app.config import Settings
from app.core.budget import ensure_budget
from app.core.identity_score import capture_wins, tier_for_capture
from app.core.ids import uuid7
from app.core.score_cache import lookup_score
from app.core.versions import require_version
from app.db.models import (
    AICall,
    Artifact,
    Event,
    InventorySnapshot,
    ItemScore,
    SafetyRejection,
    ScoreCache,
    Turn,
)
from app.db.models import Clue as ClueRow
from app.db.models import Item as ItemRow
from app.db.models import Message as MessageRow
from app.db.models import Session as SessionRow
from app.providers.registry import llm_for
from app.safety.faces import FaceFinder
from app.safety.images import open_image, reencode_jpeg
from app.safety.leak import choose_clue
from app.safety.pii import TextReader, reject_pii
from app.safety.text_gate import guard_description
from app.storage.blobs import put_blob
from app.storage.store import get_blob_store


@dataclass
class PendingCall:
    agent: str
    provider: str
    model_id: str
    prompt_version: str
    temperature: float
    latency_ms: int
    input_tokens: int
    output_tokens: int
    est_cost_usd: float
    outcome: str


@dataclass
class CaptureDraft:
    calls: list[PendingCall] = field(default_factory=list)
    timings: dict[str, int] = field(default_factory=dict)


class EmptyFinder:
    def scores(self, image: object) -> list[float]:
        del image
        return []


class EmptyReader:
    def read(self, image: object) -> list[str]:
        del image
        return []


def _now() -> datetime:
    return datetime.now(UTC)


def _fault(box: dict[str, str | None], stage: str) -> None:
    if box.get("stage") == stage:
        box["stage"] = None
        raise APIError(500, "INTERNAL", "Injected fault")


def _record(
    draft: CaptureDraft,
    *,
    agent: str,
    provider: str,
    result: object,
    prompt: str,
    temperature: float,
) -> None:
    draft.calls.append(
        PendingCall(
            agent=agent,
            provider=provider,
            model_id=str(getattr(result, "model_id", "mock-text")),
            prompt_version=prompt,
            temperature=temperature,
            latency_ms=int(getattr(result, "latency_ms", 0)),
            input_tokens=int(getattr(result, "input_tokens", 0)),
            output_tokens=int(getattr(result, "output_tokens", 0)),
            est_cost_usd=float(getattr(result, "est_cost_usd", 0)),
            outcome="ok",
        )
    )


def _reject(  # noqa: PLR0913
    db: Session,
    turn: Turn,
    draft: CaptureDraft,
    *,
    user_id: str,
    image_sha: str,
    code: str,
    title: str,
    detail: str,
    detector: str,
    status: int = 422,
) -> NoReturn:
    problem = {
        "type": f"https://mobiclues.app/errors/{code}",
        "title": title,
        "status": status,
        "code": code,
        "detail": detail,
        "retryable": False,
    }
    turn.status = "rejected"
    turn.error_code = code
    turn.response_json = {"http_status": status, "body": problem}
    turn.completed_at = _now()
    turn.timings_ms = draft.timings
    db.add(
        SafetyRejection(
            id=uuid7(),
            user_id=user_id,
            image_sha256=image_sha,
            reason_code=code,
            detector=detector,
            detail={"scores_only": True},
            created_at=_now(),
        )
    )
    db.add(
        Event(
            id=uuid7(),
            session_id=turn.session_id,
            user_id=user_id,
            turn_id=turn.id,
            type="turn.rejected",
            payload={"code": code},
            created_at=_now(),
        )
    )
    _insert_calls(db, turn.id, draft)
    db.commit()
    raise APIError(status, code, title, detail)


def _insert_calls(db: Session, turn_id: str, draft: CaptureDraft) -> None:
    for call in draft.calls:
        db.add(
            AICall(
                id=uuid7(),
                turn_id=turn_id,
                agent=call.agent,
                provider=call.provider,
                model_id=call.model_id,
                prompt_version=call.prompt_version,
                temperature=call.temperature,
                latency_ms=call.latency_ms,
                input_tokens=call.input_tokens,
                output_tokens=call.output_tokens,
                est_cost_usd=call.est_cost_usd,
                outcome=call.outcome,
                created_at=_now(),
            )
        )


async def capture_turn(
    db: Session,
    *,
    settings: Settings,
    turn: Turn,
    session: SessionRow,
    match: str,
    image_bytes: bytes,
    finder: FaceFinder,
    reader: TextReader,
    fault: dict[str, str | None] | None = None,
) -> TurnResult:
    fault = fault if fault is not None else {}
    started = time.perf_counter()
    draft = CaptureDraft()
    require_version(session, match)
    ensure_budget(db, settings)
    expected_version = session.version
    artifact = db.get(Artifact, session.artifact_id)
    if artifact is None:
        raise APIError(500, "INTERNAL", "The hidden artifact is missing")
    profile = str(artifact.profile)
    ladder = list(artifact.clue_ladder)
    aliases = list(artifact.aliases)
    name = artifact.name_en
    zh_name = artifact.name_zh_hant
    target = target_for(name, zh_name, aliases, artifact.profile)
    artifact_id = artifact.id
    db.commit()

    image_sha = hashlib.sha256(image_bytes).hexdigest()
    try:
        opened = open_image(
            image_bytes,
            max_bytes=settings.max_upload_bytes,
            max_long_side=settings.max_long_side,
            max_pixels=settings.max_megapixels * 1_000_000,
        )
    except APIError as exc:
        _reject(
            db,
            turn,
            draft,
            user_id=turn.user_id,
            image_sha=image_sha,
            code=exc.code,
            title=exc.title,
            detail=exc.detail or "",
            detector="pillow",
        )
    clean = reencode_jpeg(opened, quality=settings.jpeg_quality)
    draft.timings["validate"] = int((time.perf_counter() - started) * 1000)
    try:
        from app.safety.faces import reject_faces

        reject_faces(opened, finder, threshold=settings.face_score_threshold)
        reject_pii(reader.read(opened))
    except APIError as exc:
        _reject(
            db,
            turn,
            draft,
            user_id=turn.user_id,
            image_sha=image_sha,
            code=exc.code,
            title=exc.title,
            detail=exc.detail or "",
            detector="guardian",
        )

    provider_name = settings.provider("curator")
    llm = llm_for(settings, "curator")
    described = await describe_image(
        llm,
        clean,
        temperature=settings.temperatures["curator"],
        timeout_s=settings.text_timeout_s,
    )
    _record(
        draft,
        agent="curator",
        provider=provider_name,
        result=described,
        prompt="v1",
        temperature=settings.temperatures["curator"],
    )
    item_description = described.value
    if not isinstance(item_description, ItemDescription):
        raise APIError(502, "AI_UNAVAILABLE", "The describer could not answer")
    draft.timings["describe"] = int((time.perf_counter() - started) * 1000)
    try:
        guard_description(item_description, reader.read(opened))
    except APIError as exc:
        _reject(
            db,
            turn,
            draft,
            user_id=turn.user_id,
            image_sha=image_sha,
            code=exc.code,
            title=exc.title,
            detail=exc.detail or "",
            detector="curator",
        )

    cached = None
    if settings.score_cache:
        cached = lookup_score(
            db,
            image_sha256=hashlib.sha256(clean).hexdigest(),
            artifact_id=artifact_id,
            prompt_version=settings.prompts["assessor"],
            model_id="mock-text" if provider_name == "mock" else settings.active_models()["text"],
        )
    if cached is None:
        assessment, _samples = await score_stable(
            llm,
            item=item_description,
            profile=profile,
            image=clean,
            temperature=settings.temperatures["assessor"],
            timeout_s=settings.text_timeout_s,
            samples=samples_for(settings.provider("assessor"), settings.assessor_samples),
            extra_samples=settings.assessor_extra_samples,
            spread_limit=settings.assessor_spread,
        )
        _record(
            draft,
            agent="assessor",
            provider=provider_name,
            result=described,
            prompt=settings.prompts["assessor"],
            temperature=settings.temperatures["assessor"],
        )
        remember = settings.score_cache
    else:
        assessment = ImageAssessment.model_validate(cached)
        remember = False
    if not isinstance(assessment, ImageAssessment):
        raise APIError(502, "AI_UNAVAILABLE", "The assessor could not answer")
    raw_assessment = assessment
    assessment, similarity = apply_similarity(
        assessment, item_description, target, settings.scoring.similarity
    )
    card, index = counted_card(assessment)
    stored = evidence_for(assessment, index) | {"similarity": similarity}
    aggregate, natural_tier = summarise(card)
    winning = item_description.title if index < 0 else assessment.components[index].title
    scene_titles = [
        item_description.title,
        *(part.title for part in item_description.components),
        *(part.title for part in assessment.components),
    ]
    won = capture_wins(
        aggregate,
        threshold=settings.near_miss_aggregate,
        certain=settings.certain_aggregate,
        title=winning,
        name=name,
        aliases=[zh_name, *aliases],
    )
    tier = tier_for_capture(natural_tier, titles=scene_titles, hidden_id=artifact_id, won=won)
    if tier == "U":
        parts = stored.get("parts")
        if isinstance(parts, list):
            for part in parts:
                if isinstance(part, dict) and part.get("counted"):
                    part["tier"] = "U"
    draft.timings["score"] = int((time.perf_counter() - started) * 1000)
    _fault(fault, "after_score")
    ask = aggregate >= settings.near_miss_aggregate
    tutored = await write_clue(
        llm,
        ladder=ladder,
        level=session.clue_level,
        card=card,
        ask_question=ask,
        timeout_s=settings.text_timeout_s,
    )
    _record(
        draft,
        agent="tutor",
        provider=provider_name,
        result=tutored,
        prompt="v1",
        temperature=0.4,
    )
    reply = tutored.value
    if not isinstance(reply, TutorReply):
        raise APIError(502, "AI_UNAVAILABLE", "The tutor could not answer")
    clue_text, passed = choose_clue(reply.text, ladder[session.clue_level - 1], name, aliases)
    draft.timings["clue"] = int((time.perf_counter() - started) * 1000)
    sha = await asyncio.to_thread(put_blob, get_blob_store(), clean)
    _fault(fault, "before_commit")

    fresh = db.get(SessionRow, session.id)
    if fresh is None or fresh.version != expected_version:
        db.rollback()
        raise APIError(409, "VERSION_CONFLICT", "The expedition moved on")
    commit_started = time.perf_counter()
    if remember:
        model_id = "mock-text" if provider_name == "mock" else settings.active_models()["text"]
        db.merge(
            ScoreCache(
                image_sha256=hashlib.sha256(clean).hexdigest(),
                artifact_id=artifact_id,
                prompt_version=settings.prompts["assessor"],
                model_id=model_id,
                result_json=raw_assessment.model_dump(),
            )
        )
    item_id = uuid7()
    now = _now()
    db.add(
        ItemRow(
            id=item_id,
            owner_id=turn.user_id,
            origin="capture",
            title=item_description.title,
            description=item_description.description,
            markings=item_description.markings,
            materials=item_description.materials,
            visual_features=item_description.visual_features,
            image_sha256=sha,
            parent_a_id=None,
            parent_b_id=None,
            created_turn_id=turn.id,
            created_at=now,
        )
    )
    if fault.get("stage") == "mid_commit":
        fault["stage"] = None
        db.rollback()
        raise APIError(500, "INTERNAL", "Injected fault")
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
            model_id=draft.calls[-1].model_id if draft.calls else "mock-text",
            turn_id=turn.id,
            scored_at=now,
        )
    )
    db.add(
        ClueRow(
            id=uuid7(),
            session_id=fresh.id,
            turn_id=turn.id,
            level=fresh.clue_level,
            dimension=focus_name(card),
            text=clue_text,
            leak_check_passed=passed,
        )
    )
    messages = _messages(item_id, item_description, card, clue_text, now)
    for message in messages:
        db.add(
            MessageRow(
                id=message.id,
                session_id=fresh.id,
                turn_id=turn.id,
                role=message.role,
                agent=message.agent,
                text=message.text,
                attachment_item_id=message.attachment.item_id if message.attachment else None,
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
            payload={"kind": "capture", "aggregate": aggregate},
            created_at=now,
        )
    )
    db.add(
        Event(
            id=uuid7(),
            session_id=fresh.id,
            user_id=turn.user_id,
            turn_id=turn.id,
            type="clue.shown",
            payload={"level": fresh.clue_level},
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
    elif fresh.round_no > fresh.max_rounds:
        fresh.status = "ended"
        fresh.ended_at = now
    _insert_calls(db, turn.id, draft)
    draft.timings["commit"] = int((time.perf_counter() - commit_started) * 1000)
    draft.timings["total"] = int((time.perf_counter() - started) * 1000)
    public = _result(
        turn.id,
        fresh,
        item_id,
        item_description,
        sha,
        card,
        aggregate,
        tier,
        clue_text,
        messages,
        draft.timings,
        db,
        score_parts_from(stored),
    )
    turn.status = "completed"
    turn.response_json = {"http_status": 200, "body": public.model_dump(mode="json")}
    turn.timings_ms = draft.timings
    turn.completed_at = now
    db.commit()
    return public


def focus_name(card: ScoreCard) -> str:
    scores = {
        "conceptual": card.conceptual.score,
        "cultural": card.cultural.score,
        "visual": card.visual.score,
    }
    return min(scores, key=lambda name: scores[name])


def _messages(
    item_id: str,
    item: ItemDescription,
    card: ScoreCard,
    clue_text: str,
    now: datetime,
) -> list[Message]:
    score_text = (
        f"Conceptual {card.conceptual.score} / Cultural {card.cultural.score} / "
        f"Visual {card.visual.score}"
    )
    rows = [
        ("curator", f"I see a {item.title}.", item_id),
        ("assessor", score_text, None),
        ("tutor", clue_text, None),
    ]
    messages: list[Message] = []
    for offset, (agent, text, attachment) in enumerate(rows):
        messages.append(
            Message(
                id=uuid7(),
                role="agent",
                agent=agent,  # type: ignore[arg-type]
                text=text,
                attachment=Attachment(type="item", item_id=attachment) if attachment else None,
                created_at=now + timedelta(seconds=offset),
            )
        )
    return messages


def _result(
    turn_id: str,
    session: SessionRow,
    item_id: str,
    described: ItemDescription,
    sha: str,
    card: ScoreCard,
    aggregate: float,
    tier: str,
    clue_text: str,
    messages: list[Message],
    timings: dict[str, int],
    db: Session,
    parts: list[ScorePart],
) -> TurnResult:
    del sha
    return TurnResult(
        turn_id=turn_id,
        session=public_session(session, db),
        item=Item(
            id=item_id,
            title=described.title,
            origin="capture",
            description=described.description,
            markings=described.markings,
            materials=described.materials,
            image_url=f"/v1/items/{item_id}/image",
            parents=None,
            score=Score(
                conceptual=card.conceptual.score,
                cultural=card.cultural.score,
                visual=card.visual.score,
                aggregate=aggregate,
                tier=tier,  # type: ignore[arg-type]
            ),
            score_parts=parts,
        ),
        clue=Clue(
            level=session.clue_level if session.clue_level else 1,
            dimension=focus_name(card),
            text=clue_text,
        ),
        messages=messages,
        timings_ms=timings,
    )
