from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_user
from app.api.errors import PROBLEM_RESPONSES, APIError
from app.api.schemas import AuthRequest, AuthResponse, LoginRequest, User
from app.config import get_settings
from app.core.ids import friend_code, uuid7
from app.core.passwords import hash_password, verify_password
from app.core.security import issue_token
from app.db.models import User as UserRow

router = APIRouter(responses=PROBLEM_RESPONSES)


def role_for(friend: str) -> str:
    codes = get_settings().admin_friend_codes
    if friend.upper() in codes:
        return "admin"
    return "user"


def folded_name(name: str) -> str:
    return " ".join(name.split()).casefold()


def users_named(db: Session, name: str) -> list[UserRow]:
    target = folded_name(name)
    rows = db.scalars(select(UserRow)).all()
    return [row for row in rows if folded_name(row.display_name) == target]


def new_friend_code(db: Session) -> str:
    code = friend_code()
    while db.scalar(select(UserRow.id).where(UserRow.friend_code == code)) is not None:
        code = friend_code()
    return code


def ensure_bootstrap_admin(db: Session) -> None:
    """Create the env admin once. An existing name keeps its stored password."""
    settings = get_settings()
    name = settings.bootstrap_admin_name.strip()
    password = settings.bootstrap_admin_password
    if not name or not password:
        return
    if users_named(db, name):
        return
    now = datetime.now(UTC)
    db.add(
        UserRow(
            id=uuid7(),
            device_id=uuid7(),
            display_name=name[:80],
            friend_code=new_friend_code(db),
            role="admin",
            password_hash=hash_password(password),
            consented_at=None,
            created_at=now,
        )
    )
    db.commit()


def _public_user(row: UserRow) -> User:
    return User(
        id=row.id,
        device_id=row.device_id,
        display_name=row.display_name,
        friend_code=row.friend_code,
        role=row.role,  # type: ignore[arg-type]
        consented_at=row.consented_at,
        created_at=row.created_at,
    )


@router.post("/v1/auth/device", response_model=AuthResponse)
def authenticate(body: AuthRequest, db: Annotated[Session, Depends(get_db)]) -> AuthResponse:
    """Sign in with a device id and return a bearer token."""
    settings = get_settings()
    row = db.scalar(select(UserRow).where(UserRow.device_id == body.device_id))
    if row is None:
        row = UserRow(
            id=uuid7(),
            device_id=body.device_id,
            display_name=body.display_name[:80],
            friend_code=new_friend_code(db),
            role="user",
            password_hash=None,
            consented_at=None,
            created_at=datetime.now(UTC),
        )
        db.add(row)
        row.role = role_for(row.friend_code)
    else:
        row.display_name = body.display_name[:80]
        row.role = role_for(row.friend_code)
    db.commit()
    db.refresh(row)
    token = issue_token(row.id, settings.jwt_secret, settings.token_days)
    return AuthResponse(token=token, user=_public_user(row))


@router.post("/v1/auth/login", response_model=AuthResponse)
def login(body: LoginRequest, db: Annotated[Session, Depends(get_db)]) -> AuthResponse:
    """Sign in with a display name and password and return a bearer token."""
    matches = users_named(db, body.display_name)
    row = matches[0] if len(matches) == 1 else None
    if row is None or not verify_password(body.password, row.password_hash):
        raise APIError(
            401,
            "UNAUTHORIZED",
            "Sign in again",
            detail="That name or password is not recognised.",
        )
    if role_for(row.friend_code) == "admin":
        row.role = "admin"
    db.commit()
    settings = get_settings()
    token = issue_token(row.id, settings.jwt_secret, settings.token_days)
    return AuthResponse(token=token, user=_public_user(row))


@router.get("/v1/auth/me", response_model=User)
def current_user(user: Annotated[UserRow, Depends(require_user)]) -> User:
    """Return the signed-in user."""
    return _public_user(user)


@router.post("/v1/consent", status_code=204)
def record_consent(
    user: Annotated[UserRow, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    """Record that this player accepted research consent."""
    user.consented_at = datetime.now(UTC)
    db.add(user)
    db.commit()
    return Response(status_code=204)
