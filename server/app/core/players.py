"""MobiClues players, linked one-to-one to Supabase Auth users.

`public.users.id` is the Supabase Auth user id (the token's `sub`). The row is created on the
player's first request, from the verified token. Game data references it as before.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.schemas import User as PublicUser
from app.config import get_settings
from app.core.ids import friend_code
from app.core.supabase_auth import AuthClaims, get_auth
from app.db.models import User


def public_user(row: User) -> PublicUser:
    return PublicUser(
        id=row.id,
        device_id=row.device_id,
        display_name=row.display_name,
        friend_code=row.friend_code,
        role=row.role,  # type: ignore[arg-type]
        consented_at=row.consented_at,
        created_at=row.created_at,
    )


def new_friend_code(db: Session) -> str:
    code = friend_code()
    while db.scalar(select(User.id).where(User.friend_code == code)) is not None:
        code = friend_code()
    return code


def role_for(claims: AuthClaims, friend: str | None) -> str:
    """Admin when Supabase says so, or when the server's environment lists the email or code."""
    settings = get_settings()
    if claims.app_role == "admin":
        return "admin"
    if claims.email and claims.email in settings.admin_emails:
        return "admin"
    if friend and friend.upper() in settings.admin_friend_codes:
        return "admin"
    return "user"


def provision_player(db: Session, claims: AuthClaims) -> User:
    """The learner for a verified token, created on first use."""
    row = db.get(User, claims.user_id)
    if row is None:
        if claims.app_role is None and role_for(claims, None) != "admin":
            from app.api.errors import APIError

            raise APIError(
                401,
                "UNAUTHORIZED",
                "This account is not a MobiClues learner",
                detail="Ask an admin to create your account.",
            )
        row = User(
            id=claims.user_id,
            device_id=claims.user_id,
            display_name=claims.display_name[:80],
            friend_code=new_friend_code(db),
            role="user",
            password_hash=None,
            consented_at=None,
            created_at=datetime.now(UTC),
        )
        row.role = role_for(claims, row.friend_code)
        db.add(row)
        try:
            db.commit()
        except IntegrityError:
            # Two first requests at once: the other one created the row.
            db.rollback()
            existing = db.get(User, claims.user_id)
            if existing is None:
                raise
            return existing
        return row
    role = role_for(claims, row.friend_code)
    if row.role != role:
        row.role = role
        db.commit()
    return row


def ensure_bootstrap_admin(db: Session) -> None:
    """Create the first admin in Supabase Auth from the environment, once.

    MOBICLUES_ADMIN_EMAIL + MOBICLUES_ADMIN_PASSWORD (+ MOBICLUES_ADMIN_NAME). An existing
    account keeps its password; it is only marked admin.
    """
    settings = get_settings()
    email = settings.bootstrap_admin_email
    password = settings.bootstrap_admin_password
    if not email or not password or not settings.supabase_url:
        return
    auth = get_auth()
    name = settings.bootstrap_admin_name or email.split("@", 1)[0]
    existing = auth.find_user(email)
    if existing is None:
        user_id = auth.create_user(email=email, password=password, display_name=name, role="admin")
    else:
        user_id = str(existing["id"])
        if (existing.get("app_metadata") or {}).get("mobiclues") != "admin":
            auth.set_role(user_id, "admin")
    claims = AuthClaims(user_id=user_id, email=email, display_name=name, app_role="admin")
    provision_player(db, claims)
