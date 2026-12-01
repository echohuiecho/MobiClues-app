"""Who is signed in. Sign-in itself happens on the phone, with Supabase Auth (email + password).

The phone sends its Supabase access token; `require_user` verifies it and links the account to a
MobiClues player. The old device and name/password sign-ins answer 410 Gone.
"""

from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_user
from app.api.errors import PROBLEM_RESPONSES, APIError
from app.api.schemas import AuthRequest, AuthResponse, LoginRequest, User
from app.core.players import public_user
from app.db.models import User as UserRow

router = APIRouter(responses=PROBLEM_RESPONSES)

_GONE: dict[int | str, dict[str, Any]] = {
    410: {"description": "Retired: sign in with Supabase Auth on the phone"}
}


def _retired() -> APIError:
    return APIError(
        410,
        "GONE",
        "This sign-in has been retired",
        detail="Sign in with your email and password in the app.",
    )


@router.post("/v1/auth/device", response_model=AuthResponse, deprecated=True, responses=_GONE)
def authenticate(body: AuthRequest) -> AuthResponse:
    """Retired. Device accounts are gone; learners sign in with Supabase Auth."""
    del body
    raise _retired()


@router.post("/v1/auth/login", response_model=AuthResponse, deprecated=True, responses=_GONE)
def login(body: LoginRequest) -> AuthResponse:
    """Retired. Learners sign in with email and password through Supabase Auth on the phone."""
    del body
    raise _retired()


@router.get("/v1/auth/me", response_model=User)
def current_user(user: Annotated[UserRow, Depends(require_user)]) -> User:
    """Return the learner for the Supabase access token."""
    return public_user(user)


@router.post("/v1/consent", status_code=204)
def record_consent(
    user: Annotated[UserRow, Depends(require_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    """Record that this learner accepted research consent."""
    user.consented_at = datetime.now(UTC)
    db.add(user)
    db.commit()
    return Response(status_code=204)
