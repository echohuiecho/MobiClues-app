from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.errors import APIError
from app.config import Settings
from app.db.models import AICall


def spent_today(db: Session) -> float:
    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    total = db.scalar(select(func.sum(AICall.est_cost_usd)).where(AICall.created_at >= start))
    return float(total or 0.0)


def ensure_budget(db: Session, settings: Settings) -> None:
    if spent_today(db) >= settings.daily_usd_cap:
        raise APIError(
            503,
            "BUDGET_EXCEEDED",
            "Today's AI limit has been reached",
            detail="The server has reached today's AI limit.",
            retryable=False,
        )
