from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header
from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_user
from app.api.errors import PROBLEM_RESPONSES, APIError
from app.api.inventory import owned_active
from app.api.schemas import TradableItem, TradableItemList, Trade, TradeList, TradeOffer
from app.core.idempotency import claim_turn, fail_turn, request_hash
from app.core.ids import uuid7
from app.db.models import Discovery, User
from app.db.models import Item as ItemRow
from app.db.models import Trade as TradeRow

router = APIRouter(responses=PROBLEM_RESPONSES)


def _public(db: Session, row: TradeRow) -> Trade:
    offered = db.get(ItemRow, row.offered_item_id)
    requested = db.get(ItemRow, row.requested_item_id) if row.requested_item_id else None
    return Trade(
        id=row.id,
        from_user_id=row.from_user_id,
        to_user_id=row.to_user_id,
        offered_item_id=row.offered_item_id,
        requested_item_id=row.requested_item_id,
        status=row.status,  # type: ignore[arg-type]
        version=row.version,
        created_at=row.created_at,
        resolved_at=row.resolved_at,
        offered_title=None if offered is None else offered.title,
        requested_title=None if requested is None else requested.title,
    )


def _owned(db: Session, user: User, item_id: str) -> ItemRow:
    row = db.get(ItemRow, item_id)
    if row is None or not owned_active(row, user.id):
        raise APIError(403, "ITEM_NOT_OWNED", "That item isn't in your inventory")
    return row


@router.post("/v1/trades", response_model=Trade, status_code=201)
def offer_trade(
    body: TradeOffer,
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
) -> Trade:
    """Offer an owned item to another learner, as a swap or a gift."""
    digest = request_hash(body.model_dump())
    turn, replay = claim_turn(
        db, user_id=user.id, session_id=None, key=idempotency_key, kind="chat", digest=digest
    )
    if replay is not None and int(replay["http_status"]) == 201:
        return Trade.model_validate(replay["body"])
    other = db.scalar(select(User).where(User.friend_code == body.to_friend_code))
    if other is None:
        fail_turn(db, turn, "USER_NOT_FOUND")
        raise APIError(404, "USER_NOT_FOUND", "No learner has that friend code")
    ids = [i for i in (body.offered_item_id, body.requested_item_id) if i]
    if db.scalar(select(Discovery.item_id).where(Discovery.item_id.in_(ids))):
        fail_turn(db, turn, "ITEM_NOT_OWNED")
        raise APIError(403, "ITEM_NOT_OWNED", "Learning items belong to their session")
    _owned(db, user, body.offered_item_id)
    if body.requested_item_id:
        requested = db.get(ItemRow, body.requested_item_id)
        if not owned_active(requested, other.id):
            fail_turn(db, turn, "ITEM_NOT_OWNED")
            raise APIError(403, "ITEM_NOT_OWNED", "That item isn't in your inventory")
    now = datetime.now(UTC)
    row = TradeRow(
        id=uuid7(),
        from_user_id=user.id,
        to_user_id=other.id,
        offered_item_id=body.offered_item_id,
        requested_item_id=body.requested_item_id,
        status="open",
        version=1,
        created_at=now,
        resolved_at=None,
    )
    db.add(row)
    public = _public(db, row)
    turn.status = "completed"
    turn.response_json = {"http_status": 201, "body": public.model_dump(mode="json")}
    turn.completed_at = now
    db.commit()
    db.refresh(row)
    return _public(db, row)


@router.get("/v1/trades", response_model=TradeList)
def list_trades(
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
    status: str | None = None,
) -> TradeList:
    """List trades sent or received by the signed-in learner."""
    query = select(TradeRow).where(
        or_(TradeRow.from_user_id == user.id, TradeRow.to_user_id == user.id)
    )
    if status:
        query = query.where(TradeRow.status == status)
    rows = db.scalars(query.order_by(TradeRow.created_at.desc()))
    return TradeList(trades=[_public(db, row) for row in rows])


@router.get("/v1/players/{friend_code}/items", response_model=TradableItemList)
def player_items(
    friend_code: str,
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
) -> TradableItemList:
    """Active items another learner can give back. Titles only, no scores."""
    code = friend_code.strip().upper()
    if code == user.friend_code:
        raise APIError(
            422, "VALIDATION_ERROR", "That is your friend code", "Ask a different learner."
        )
    other = db.scalar(select(User).where(User.friend_code == code))
    if other is None:
        raise APIError(404, "USER_NOT_FOUND", "No learner has that friend code")
    rows = db.scalars(
        select(ItemRow)
        .where(
            ItemRow.owner_id == other.id,
            ItemRow.discarded_at.is_(None),
            ItemRow.id.not_in(select(Discovery.item_id)),
        )
        .order_by(ItemRow.created_at.desc(), ItemRow.id)
    )
    return TradableItemList(items=[TradableItem(id=row.id, title=row.title) for row in rows])


def _close(db: Session, trade_id: str, user: User, status: str, *, recipient: bool) -> Trade:
    db.commit()
    bind = db.get_bind()
    if bind.dialect.name == "sqlite":
        # SQLite: take the write lock now. Elsewhere the trade's version guard
        # (version_id_col) rejects a second close of the same offer at commit.
        db.execute(text("BEGIN IMMEDIATE"))
    row = db.get(TradeRow, trade_id)
    if row is None:
        db.rollback()
        raise APIError(404, "VALIDATION_ERROR", "That trade was not found")
    actor = row.to_user_id if recipient else row.from_user_id
    if actor != user.id or row.status != "open":
        db.rollback()
        raise APIError(409, "TRADE_STALE", "That offer changed")
    now = datetime.now(UTC)
    if status == "accepted":
        offered = db.get(ItemRow, row.offered_item_id)
        if not owned_active(offered, row.from_user_id):
            db.rollback()
            raise APIError(409, "TRADE_STALE", "That offer changed")
        assert offered is not None
        offered.owner_id = row.to_user_id
        if row.requested_item_id:
            requested = db.get(ItemRow, row.requested_item_id)
            if not owned_active(requested, row.to_user_id):
                db.rollback()
                raise APIError(409, "TRADE_STALE", "That offer changed")
            assert requested is not None
            requested.owner_id = row.from_user_id
    row.status = status
    row.version += 1
    row.resolved_at = now
    db.commit()
    db.refresh(row)
    return _public(db, row)


@router.post("/v1/trades/{id}/accept", response_model=Trade)
def accept_trade(
    id: str,
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
) -> Trade:
    """Accept an open offer and move ownership."""
    del idempotency_key
    return _close(db, id, user, "accepted", recipient=True)


@router.post("/v1/trades/{id}/decline", response_model=Trade)
def decline_trade(
    id: str,
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
) -> Trade:
    """Decline an open offer and leave ownership where it was."""
    del idempotency_key
    return _close(db, id, user, "declined", recipient=True)


@router.post("/v1/trades/{id}/cancel", response_model=Trade)
def cancel_trade(
    id: str,
    user: Annotated[User, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
) -> Trade:
    """Cancel an offer the signed-in learner sent."""
    del idempotency_key
    return _close(db, id, user, "cancelled", recipient=False)
