from datetime import UTC, datetime, timedelta

import jwt

from app.api.errors import APIError


def issue_token(user_id: str, secret: str, days: int) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": user_id,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(days=days)).timestamp()),
    }
    token = jwt.encode(payload, secret, algorithm="HS256")
    return token if isinstance(token, str) else token.decode()


def read_user_id(token: str, secret: str) -> str:
    try:
        payload = jwt.decode(token, secret, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise APIError(401, "UNAUTHORIZED", "Sign in again") from exc
    subject = payload.get("sub")
    if not isinstance(subject, str) or not subject:
        raise APIError(401, "UNAUTHORIZED", "Sign in again")
    return subject
