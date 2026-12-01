"""Commit one learning discovery, its evidence and its replay envelope together."""

import asyncio
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.agents.discovery import (
    aggregate,
    create_photo,
    fuse_items,
    generate,
    image_hash,
    score_input,
    scoring_prompt,
)
from app.agents.discovery_schemas import Creation, FusedCreation, Relevance
from app.api.errors import APIError
from app.api.inventory import public_item
from app.api.schemas import Attachment, Clue, DiscoveryContext, Message, Score, TurnResult
from app.api.sessions import public_session
from app.config import Settings
from app.core.budget import ensure_budget
from app.core.curated import assigned
from app.core.idempotency import fail_turn, request_hash
from app.core.ids import uuid7
from app.core.orchestrator import CaptureDraft, _insert_calls, _reject
from app.core.versions import require_version
from app.db.models import (
    Artifact,
    Discovery,
    Event,
    InventorySnapshot,
    Item,
    ItemScore,
    LearningAction,
    ScoreCache,
    SessionRound,
    Turn,
)
from app.db.models import Clue as ClueRow
from app.db.models import Message as MessageRow
from app.db.models import Session as Game
from app.safety.faces import FaceFinder, reject_faces
from app.safety.images import open_image, reencode_jpeg
from app.safety.pii import TextReader, reject_pii
from app.storage.blobs import put_blob
from app.storage.store import get_blob_store


def parent_data(db: Session, item: Item, session_id: str) -> dict[str, object]:
    record = db.get(Discovery, item.id)
    if record is None or record.session_id != session_id:
        raise APIError(403, "ITEM_NOT_OWNED", "Choose an item from this expedition")
    return {"title": item.title, "description": item.description, "attributes": record.attributes}


def relevance_clue(round_no: int, score: Score, previous: float | None) -> Clue:
    if previous is None:
        direction = "Your first clue."
    elif score.aggregate > previous:
        direction = "Closer than your previous item."
    elif score.aggregate < previous:
        direction = "Further from the target than your previous item."
    else:
        direction = "The same relevance as your previous item."
    return Clue(
        level=round_no,
        dimension="relevance",
        text=f"{score.tier} · {score.aggregate:.1f}/10. {direction}",
    )


async def discover(
    db: Session,
    settings: Settings,
    game: Game,
    turn: Turn,
    match: str,
    *,
    note: str | None,
    finder: FaceFinder,
    reader: TextReader,
    photo: bytes | None = None,
    parents: tuple[Item, Item] | None = None,
) -> TurnResult:
    require_version(game, match)
    if (photo is None) == (parents is None):
        raise ValueError("Supply a photo or a pair of parents")
    ensure_budget(db, settings)
    snapshot = db.get_one(SessionRound, (game.id, game.round_no))
    try:
        progress = snapshot.progress().capture() if parents is None else snapshot.progress().fuse()
    except ValueError as exc:
        raise APIError(409, "VALIDATION_ERROR", str(exc)) from exc
    artifact = assigned(db, game.id, db.get_one(Artifact, game.artifact_id))
    profile = {
        "title": artifact.name_en,
        "reference": artifact.reveal.get("summary", ""),
        "profile": artifact.profile,
        "anchors": artifact.profile.get("anchors", []),
        "corpus_version": artifact.corpus_version,
    }
    first_round_capture = photo is not None and game.round_no == 1
    profile_version = request_hash(profile)
    parent_inputs = [parent_data(db, item, game.id) for item in parents] if parents else []
    parent_ids = (parents[0].id, parents[1].id) if parents else (None, None)
    game_id, owner, turn_id, artifact_id = game.id, game.user_id, turn.id, artifact.id
    db.rollback()
    draft = CaptureDraft()
    item: Creation
    origin = "fusion" if parents else "capture"
    policy = settings.learning_scoring
    try:
        if note:
            reject_pii([note])
        if photo is not None:
            opened = open_image(
                photo,
                max_bytes=settings.max_upload_bytes,
                max_long_side=settings.max_long_side,
                max_pixels=settings.max_megapixels * 1_000_000,
            )
            reject_faces(opened, finder, threshold=settings.face_score_threshold)
            reject_pii(reader.read(opened))
            clean = reencode_jpeg(opened, quality=settings.jpeg_quality)
            if first_round_capture:
                duplicate = db.scalar(
                    select(Discovery.item_id)
                    .join(Item, Item.id == Discovery.item_id)
                    .where(
                        Discovery.session_id == game_id,
                        Discovery.round_no == 1,
                        Item.origin == "capture",
                        Item.image_sha256 == image_hash(clean),
                    )
                    .limit(1)
                )
                db.rollback()
                if duplicate:
                    raise APIError(409, "VALIDATION_ERROR", "Choose a photo of a different object")
            described = await create_photo(settings, draft, clean, note)
            if not described.valid:
                raise APIError(422, "NOT_INANIMATE", "Choose a clear photo of a single object")
            reject_pii(
                [
                    described.title,
                    described.description,
                    *described.attributes.model_dump().values(),
                ]
            )
            item = described
        else:
            item, clean = await fuse_items(settings, draft, parent_inputs, note)
        inputs = score_input(item, "photo" if photo is not None else "fusion", note)
        prompt = scoring_prompt(profile)
        provider = settings.provider("assessor")
        model = settings.model_for("assessor")
        cache_key = request_hash(
            [
                image_hash(clean),
                profile_version,
                inputs,
                prompt,
                policy.model_dump(),
                provider,
                model,
                settings.temperatures["assessor"],
            ]
        )
        identity = (cache_key, artifact_id, "discovery-v3", model)
        cached = db.get(ScoreCache, identity) if settings.score_cache else None
        relevance = Relevance.model_validate(cached.result_json) if cached else None
        db.rollback()
        cache_miss = relevance is None
        if relevance is None:
            relevance = await generate(
                settings, draft, "assessor", prompt, inputs, clean, Relevance
            )
            model = draft.calls[-1].model_id
        if "person" in relevance.flags:
            raise APIError(422, "NOT_INANIMATE", "Choose an object without a person in frame")
        if "inappropriate" in relevance.flags:
            raise APIError(422, "UNSAFE_CONTENT", "Choose an object suitable for this activity")
        sha = await asyncio.to_thread(put_blob, get_blob_store(), clean)
    except APIError as exc:
        if photo is not None and exc.status in (413, 415, 422):
            _reject(
                db,
                turn,
                draft,
                user_id=owner,
                image_sha=image_hash(photo),
                code=exc.code,
                title=exc.title,
                detail="",
                detector="discovery",
                status=exc.status,
            )
        _insert_calls(db, turn_id, draft)
        fail_turn(db, turn, exc.code)
        raise
    except Exception as exc:
        _insert_calls(db, turn_id, draft)
        fail_turn(db, turn, "AI_UNAVAILABLE")
        raise APIError(
            502, "AI_UNAVAILABLE", "The discovery could not be completed", retryable=True
        ) from exc

    game = db.get_one(Game, game_id)
    try:
        require_version(game, match)
    except APIError:
        _insert_calls(db, turn_id, draft)
        fail_turn(db, turn, "VERSION_CONFLICT")
        raise
    snapshot = db.get_one(SessionRound, (game.id, game.round_no))
    turn = db.get_one(Turn, turn_id)
    previous = db.scalar(
        select(ItemScore.aggregate)
        .join(Discovery, Discovery.score_id == ItemScore.id)
        .where(Discovery.session_id == game_id)
        .order_by(ItemScore.scored_at.desc(), ItemScore.id.desc())
        .limit(1)
    )
    owned = list(db.scalars(select(Discovery.item_id).where(Discovery.session_id == game_id)))
    public = public_session(game, db)
    score = aggregate(relevance, policy)
    clue = relevance_clue(game.round_no, score, previous)
    now = datetime.now(UTC)
    item_id, score_id, clue_id = uuid7(), uuid7(), uuid7()
    row = Item(
        id=item_id,
        owner_id=owner,
        origin=origin,
        title=item.title,
        description=item.description,
        markings=[],
        materials=[item.attributes.material],
        visual_features=[item.attributes.appearance],
        image_sha256=sha,
        parent_a_id=parent_ids[0],
        parent_b_id=parent_ids[1],
        created_turn_id=turn_id,
        created_at=now,
    )
    lineage = item.lineage.model_dump() if isinstance(item, FusedCreation) else None
    context = DiscoveryContext(
        session_id=game_id,
        round_no=game.round_no,
        learner_note=note,
        attributes=item.attributes.model_dump(),
        lineage=lineage,
        clue=clue.text,
    )
    stored_score = ItemScore(
        id=score_id,
        item_id=item_id,
        session_id=game_id,
        artifact_id=artifact_id,
        **score.model_dump(),
        evidence=relevance.model_dump() | {"profile": profile, "policy": policy.model_dump()},
        samples=[],
        prompt_version="discovery-v3",
        model_id=model,
        turn_id=turn_id,
        scored_at=now,
    )
    shown = public_item(row, stored_score)
    shown.discovery = context
    message = Message(
        id=uuid7(),
        role="agent",
        agent="tutor",
        text=clue.text,
        entry_type="clue",
        attachment=Attachment(type="item", item_id=item_id),
        created_at=now,
    )
    game.version += 1
    game.best_aggregate = max(game.best_aggregate or 0, score.aggregate)
    public.version, public.best_aggregate, public.current_clue = (
        game.version,
        game.best_aggregate,
        clue,
    )
    result = TurnResult(
        turn_id=turn_id, session=public, item=shown, clue=clue, messages=[message], timings_ms={}
    )
    try:
        db.add(row)
        db.flush()
        db.add_all(
            [
                stored_score,
                ClueRow(
                    id=clue_id,
                    session_id=game_id,
                    turn_id=turn_id,
                    level=clue.level,
                    dimension=clue.dimension,
                    text=clue.text,
                    leak_check_passed=True,
                ),
            ]
        )
        db.flush()
        db.add(
            Discovery(
                item_id=item_id,
                session_id=game_id,
                round_no=progress.round_no,
                turn_id=turn_id,
                score_id=score_id,
                clue_id=clue_id,
                parent_a_id=parent_ids[0],
                parent_b_id=parent_ids[1],
                attributes=context.attributes,
                lineage=lineage,
                learner_note=note,
                policy_version=policy.version,
                profile_version=profile_version,
            )
        )
        db.add(
            LearningAction(
                turn_id=turn_id, session_id=game_id, round_no=progress.round_no, action=origin
            )
        )
        snapshot.photos, snapshot.fusions = progress.photos, progress.fusions
        snapshot.debriefed, snapshot.latest_clue_id = False, clue_id
        snapshot.turn_sequence += 1
        if public.learning:
            public.learning.photos, public.learning.fusions = progress.photos, progress.fusions
            public.learning.debriefed, public.learning.can_close = False, False
            result.session.learning = public.learning
        db.add_all(
            [
                MessageRow(
                    id=message.id,
                    session_id=game_id,
                    turn_id=turn_id,
                    role="agent",
                    agent="tutor",
                    text=clue.text,
                    entry_type="clue",
                    attachment_item_id=item_id,
                    created_at=now,
                ),
                InventorySnapshot(
                    id=uuid7(),
                    user_id=owner,
                    session_id=game_id,
                    turn_id=turn_id,
                    item_ids=[*owned, item_id],
                ),
                Event(
                    id=uuid7(),
                    user_id=owner,
                    session_id=game_id,
                    turn_id=turn_id,
                    type="discovery.completed",
                    payload={
                        "item_id": item_id,
                        "clue_id": clue_id,
                        "score_id": score_id,
                        "round": progress.round_no,
                        "sequence": snapshot.turn_sequence,
                    },
                    created_at=now,
                ),
            ]
        )
        if cache_miss and settings.score_cache:
            db.execute(
                insert(ScoreCache)
                .values(
                    image_sha256=cache_key,
                    artifact_id=artifact_id,
                    prompt_version=identity[2],
                    model_id=identity[3],
                    result_json=relevance.model_dump(),
                )
                .on_conflict_do_nothing()
            )
        _insert_calls(db, turn_id, draft)
        turn.status, turn.completed_at = "completed", now
        turn.response_json = {"http_status": 200, "body": result.model_dump(mode="json")}
        db.commit()
    except Exception:
        db.rollback()
        _insert_calls(db, turn_id, draft)
        fail_turn(db, turn, "DISCOVERY_CONFLICT")
        raise
    return result
