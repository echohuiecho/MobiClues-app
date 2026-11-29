"""A stand-in for Supabase Auth: a signing key, its JWKS, the admin API, and token minting.

Tokens are real ES256 JWTs shaped like Supabase's (iss, aud, role, app_metadata, user_metadata),
so the server's verification code runs unchanged.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

import httpx
import jwt
from app.config import get_settings
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

KID = "test-key-1"
_PRIVATE = ec.generate_private_key(ec.SECP256R1())
_PUBLIC_JWK = {
    **json.loads(jwt.algorithms.ECAlgorithm.to_jwk(_PRIVATE.public_key())),
    "kid": KID,
    "alg": "ES256",
    "use": "sig",
}


@dataclass
class FakeSupabaseAuth:
    users: dict[str, dict[str, Any]] = field(default_factory=dict)
    jwks_calls: int = 0

    def reset(self) -> None:
        self.users.clear()
        self.jwks_calls = 0

    def add_user(self, email: str, display_name: str, role: str | None = "player") -> str:
        user_id = str(uuid.uuid4())
        self.users[user_id] = {
            "id": user_id,
            "email": email.lower(),
            "password": "",
            "user_metadata": {"display_name": display_name},
            "app_metadata": {"mobiclues": role} if role else {},
        }
        return user_id

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/auth/v1/.well-known/jwks.json":
            self.jwks_calls += 1
            return httpx.Response(200, json={"keys": [_PUBLIC_JWK]})
        if not path.startswith("/auth/v1/admin/users"):
            return httpx.Response(404)
        key = get_settings().supabase_service_role_key
        if (
            request.headers.get("authorization") != f"Bearer {key}"
            or request.headers.get("apikey") != key
        ):
            return httpx.Response(401, json={"msg": "invalid JWT"})
        if request.method == "POST":
            body = json.loads(request.content)
            email = str(body["email"]).lower()
            if any(user["email"] == email for user in self.users.values()):
                return httpx.Response(
                    422,
                    json={"code": 422, "error_code": "email_exists", "msg": "already registered"},
                )
            if len(str(body.get("password", ""))) < 6:
                return httpx.Response(
                    422, json={"error_code": "weak_password", "msg": "Password too short"}
                )
            user_id = str(uuid.uuid4())
            self.users[user_id] = {
                "id": user_id,
                "email": email,
                "password": body["password"],
                "user_metadata": body.get("user_metadata", {}),
                "app_metadata": body.get("app_metadata", {}),
            }
            return httpx.Response(200, json=self.users[user_id])
        if request.method == "GET":
            return httpx.Response(200, json={"users": list(self.users.values())})
        if request.method == "PUT":
            user_id = path.rsplit("/", 1)[1]
            user = self.users.get(user_id)
            if user is None:
                return httpx.Response(404, json={"msg": "User not found"})
            body = json.loads(request.content)
            user["app_metadata"] = {**user["app_metadata"], **body.get("app_metadata", {})}
            return httpx.Response(200, json=user)
        return httpx.Response(405)

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)

    def token_for(
        self, user_id: str, *, expires_in: int = 3600, issuer: str | None = None, skew: int = 0
    ) -> str:
        user = self.users[user_id]
        now = int(time.time())
        claims = {
            "iss": issuer or f"{get_settings().supabase_url.rstrip('/')}/auth/v1",
            "aud": "authenticated",
            "sub": user_id,
            "role": "authenticated",
            "email": user["email"],
            "iat": now + skew,
            "exp": now + expires_in,
            "app_metadata": {"provider": "email", **user["app_metadata"]},
            "user_metadata": user["user_metadata"],
        }
        return jwt.encode(claims, _PRIVATE, algorithm="ES256", headers={"kid": KID})


FAKE_AUTH = FakeSupabaseAuth()
_DEVICES: dict[str, str] = {}


class _Signed:
    """Shaped like the old /v1/auth/device response, so tests read it the same way."""

    def __init__(self, token: str, user: dict[str, Any]) -> None:
        self.status_code = 200
        self._body = {"token": token, "user": user}
        self.text = json.dumps(self._body)

    def json(self) -> dict[str, Any]:
        return self._body


def sign_in(client: TestClient, json: dict[str, str], role: str = "player") -> _Signed:
    """Sign a player in the way the phone now does: a Supabase token, then GET /v1/auth/me.

    The same device_id always maps to the same Supabase user, like the old device sign-in.
    """
    device = json["device_id"]
    user_id = _DEVICES.get(device)
    if user_id is None or user_id not in FAKE_AUTH.users:
        user_id = FAKE_AUTH.add_user(f"{device}@players.test", json["display_name"], role)
        _DEVICES[device] = user_id
    token = FAKE_AUTH.token_for(user_id)
    me = client.get("/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200, me.text
    return _Signed(token, me.json())


def reset_auth_state() -> None:
    FAKE_AUTH.reset()
    _DEVICES.clear()
