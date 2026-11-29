from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.errors import APIError
from app.config import Settings
from app.db.models import AICall


def spent_today(db: Session) -> float:
    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    total = 0.0
    for row in db.scalars(select(AICall)).all():
        created = row.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=UTC)
        if created >= start:
            total += row.est_cost_usd
    return total


def ensure_budget(db: Session, settings: Settings) -> None:
    if spent_today(db) >= settings.daily_usd_cap:
        raise APIError(
            503,
            "BUDGET_EXCEEDED",
            "Today's AI limit has been reached",
            detail="The server has reached today's AI limit.",
            retryable=False,
        )
