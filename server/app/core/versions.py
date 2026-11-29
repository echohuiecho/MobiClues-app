from app.api.errors import APIError
from app.db.models import Session


def require_version(session: Session, header: str) -> None:
    if session.status != "active":
        raise APIError(
            410,
            "SESSION_ENDED",
            "This expedition has ended",
            detail="The reveal is ready.",
        )
    raw = header.strip()
    if raw.startswith('"') and raw.endswith('"'):
        raw = raw[1:-1]
    try:
        version = int(raw)
    except ValueError as exc:
        raise APIError(409, "VERSION_CONFLICT", "The expedition moved on") from exc
    if version != session.version:
        raise APIError(
            409,
            "VERSION_CONFLICT",
            "The expedition moved on",
            detail="Fetch the session and send the turn again.",
        )
