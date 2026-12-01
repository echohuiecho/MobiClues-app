from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.api.errors import APIError
from app.db.models import User
from app.db.session import get_engine

_bearer = HTTPBearer(auto_error=False)


def get_db() -> Iterator[Session]:
    database = Session(get_engine())
    try:
        yield database
    finally:
        database.close()


def require_user(
    db: Annotated[Session, Depends(get_db)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)] = None,
) -> User:
    """The learner for the Supabase Auth access token in the Authorization header."""
    from app.core.players import provision_player
    from app.core.supabase_auth import get_auth

    token = credentials.credentials.strip() if credentials is not None else ""
    if not token:
        raise APIError(401, "UNAUTHORIZED", "Sign in again")
    claims = get_auth().verify(token)
    return provision_player(db, claims)


def require_admin(user: Annotated[User, Depends(require_user)]) -> User:
    if user.role != "admin":
        raise APIError(403, "FORBIDDEN", "Admins only")
    return user
