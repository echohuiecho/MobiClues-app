from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.api.errors import APIError
from app.config import get_settings
from app.core.security import read_user_id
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
    token = credentials.credentials.strip() if credentials is not None else ""
    if not token:
        raise APIError(401, "UNAUTHORIZED", "Sign in again")
    user_id = read_user_id(token, get_settings().jwt_secret)
    user = db.get(User, user_id)
    if user is None:
        raise APIError(401, "UNAUTHORIZED", "Sign in again")
    return user


def require_admin(user: Annotated[User, Depends(require_user)]) -> User:
    if user.role != "admin":
        raise APIError(403, "FORBIDDEN", "Admins only")
    return user
