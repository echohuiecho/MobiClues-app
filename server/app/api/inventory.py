from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_user
from app.api.errors import PROBLEM_RESPONSES, APIError
from app.api.schemas import (
    DiscoveryContext,
    HistoricalScore,
    Item,
    ItemDetail,
    ItemPage,
    Score,
    score_parts_from,
)
from app.core.ids import uuid7
from app.db.models import Clue, Discovery, Event, ItemScore, Trade, User
from app.db.models import Item as ItemRow
from app.db.models import Session as Game
from app.storage.blobs import get_blob
from app.storage.store import get_blob_store

router = APIRouter(responses=PROBLEM_RESPONSES)
_PAGE = 20


def is_active(row: ItemRow) -> bool:
    return row.discarded_at is None


def owned_active(row: ItemRow | None, user_id: str) -> bool:
    return row is not None and row.owner_id == user_id and is_active(row)


def public_item(row: ItemRow, score: ItemScore | None) -> Item:
    parents = [parent for parent in (row.parent_a_id, row.parent_b_id) if parent]
    parts = score_parts_from(None if score is None else score.evidence)
    counted = next((part.score for part in parts if part.counted), None)
    shown = counted
    if shown is None and score is not None:
        shown = Score(
            conceptual=score.conceptual,
            cultural=score.cultural,
            visual=score.visual,
            aggregate=score.aggregate,
            tier=score.tier,  # type: ignore[arg-type]
        )
    return Item(
        id=row.id,
        title=row.title,
        origin=row.origin,  # type: ignore[arg-type]
        description=row.description,
        markings=list(row.markings or []),
        materials=list(row.materials or []),
        image_url=f"/v1/items/{row.id}/image",
        parents=parents or None,
        score=shown,
        score_parts=parts,
    )


def scored_item(db: Session, row: ItemRow, score: ItemScore | None) -> Item:
    record = db.get(Discovery, row.id)
    if record is None:
        return public_item(row, score)
    return discovery_item(
        row, record, db.get_one(ItemScore, record.score_id), db.get_one(Clue, record.clue_id)
    )


def discovery_item(row: ItemRow, record: Discovery, score: ItemScore, clue: Clue) -> Item:
    result = public_item(row, score)
    result.discovery = DiscoveryContext(
        session_id=record.session_id,
        round_no=record.round_no,
        attributes=record.attributes,
        lineage=record.lineage,
        learner_note=record.learner_note,
        clue=clue.text,
    )
    return result


def latest_score(db: Session, item_id: str) -> ItemScore | None:
    return db.scalar(
        select(ItemScore).where(ItemScore.item_id == item_id).order_by(ItemScore.scored_at.desc())
    )


def _require_active(row: ItemRow | None, user: User) -> ItemRow:
    if row is None:
        raise APIError(404, "VALIDATION_ERROR", "That item was not found")
    if not owned_active(row, user.id):
        raise APIError(403, "ITEM_NOT_OWNED", "That item isn't in your inventory")
    return row


@router.get("/v1/inventory", response_model=ItemPage)
def inventory(
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
    cursor: str | None = None,
    session_id: str | None = None,
) -> ItemPage:
    """List the signed-in learner's active inventory cards."""
    if session_id:
        game = db.get(Game, session_id)
        if game is None or game.user_id != user.id or game.deleted_at is not None:
            raise APIError(404, "VALIDATION_ERROR", "That session was not found")
    else:
        game = db.scalar(
            select(Game)
            .where(Game.user_id == user.id, Game.status == "active")
            .order_by(Game.started_at.desc(), Game.id.desc())
            .limit(1)
        )
    discoveries = select(Discovery.item_id)
    scope = (
        ItemRow.id.in_(discoveries.where(Discovery.session_id == game.id))
        if game and game.workflow_version == "learning_v1"
        else ItemRow.id.not_in(discoveries)
    )
    rows = list(
        db.scalars(
            select(ItemRow).where(
                ItemRow.owner_id == user.id, ItemRow.discarded_at.is_(None), scope
            )
        )
    )
    rows.sort(key=lambda row: (row.created_at, row.id), reverse=True)
    if cursor:
        ids = [row.id for row in rows]
        if cursor in ids:
            rows = rows[ids.index(cursor) + 1 :]
    page = rows[:_PAGE]
    next_cursor = page[-1].id if len(rows) > _PAGE else None
    return ItemPage(
        items=[scored_item(db, row, latest_score(db, row.id)) for row in page],
        next_cursor=next_cursor,
    )


@router.get("/v1/items/{id}", response_model=ItemDetail)
def item_detail(
    id: str,
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ItemDetail:
    """Return one owned item with its score history and parents."""
    row = _require_active(db.get(ItemRow, id), user)
    history = list(
        db.scalars(select(ItemScore).where(ItemScore.item_id == id).order_by(ItemScore.scored_at))
    )
    parents = []
    for parent_id in (row.parent_a_id, row.parent_b_id):
        if parent_id is None:
            continue
        parent = db.get(ItemRow, parent_id)
        if parent is not None:
            parents.append(scored_item(db, parent, latest_score(db, parent.id)))
    item = scored_item(db, row, history[-1] if history else None)
    return ItemDetail(
        **item.model_dump(),
        scores=[
            HistoricalScore(
                conceptual=score.conceptual,
                cultural=score.cultural,
                visual=score.visual,
                aggregate=score.aggregate,
                tier=score.tier,  # type: ignore[arg-type]
                session_id=score.session_id,
                scored_at=score.scored_at,
            )
            for score in history
        ],
        parent_items=parents,
    )


@router.delete("/v1/items/{id}", status_code=204)
def discard_item(
    id: str,
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    """Throw an owned item away. A second delete of a discarded item is empty."""
    row = db.get(ItemRow, id)
    if row is None:
        raise APIError(404, "VALIDATION_ERROR", "That item was not found")
    if row.owner_id != user.id:
        raise APIError(403, "ITEM_NOT_OWNED", "That item isn't in your inventory")
    if db.get(Discovery, row.id) is not None:
        raise APIError(409, "VALIDATION_ERROR", "Keep this item for the session debrief")
    if row.discarded_at is not None:
        return
    now = datetime.now(UTC)
    open_trades = list(
        db.scalars(
            select(Trade).where(
                Trade.status == "open",
                or_(Trade.offered_item_id == id, Trade.requested_item_id == id),
            )
        )
    )
    for trade in open_trades:
        trade.status = "cancelled"
        trade.resolved_at = now
        trade.version += 1
    row.discarded_at = now
    db.add(
        Event(
            id=uuid7(),
            session_id=None,
            user_id=user.id,
            turn_id=None,
            type="item.discarded",
            payload={"item_id": id, "cancelled_trades": [trade.id for trade in open_trades]},
            created_at=now,
        )
    )
    db.commit()


@router.get("/v1/items/{id}/image")
def item_image(
    id: str,
    request: Request,
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    """Return the picture stored for an owned item."""
    row = db.get(ItemRow, id)
    if row is None or row.image_sha256 is None:
        raise APIError(404, "VALIDATION_ERROR", "That item was not found")
    _require_active(row, user)
    etag = f'"{row.image_sha256}"'
    headers = {"ETag": etag, "Cache-Control": "public, max-age=31536000, immutable"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    data = get_blob(get_blob_store(), row.image_sha256)
    if data is None:
        raise APIError(404, "VALIDATION_ERROR", "That picture was not found")
    return Response(content=data, media_type="image/jpeg", headers=headers)
