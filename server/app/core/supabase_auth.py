"""Supabase Auth on the server: verify the phone's access tokens, and manage accounts as admin.

The phone signs in with email and password through supabase-js and sends the Supabase access
token as `Authorization: Bearer ...`. The server verifies it locally against the project's
public signing keys (JWKS, ES256/RS256), or against SUPABASE_JWT_SECRET on projects that still
use the legacy HS256 secret.

Only accounts made for MobiClues are let in: their `app_metadata.mobiclues` is "player" or
"admin", which only the service-role key can set. Someone who signs up on their own with the
public anon key has no such claim and gets 401.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx
import jwt

from app.api.errors import APIError
from app.config import Settings, get_settings

ROLE_CLAIM = "mobiclues"
_JWKS_TTL_S = 600.0


@dataclass(frozen=True)
class AuthClaims:
    user_id: str
    email: str
    display_name: str
    app_role: str | None


def _unauthorized(title: str = "Sign in again", detail: str | None = None) -> APIError:
    return APIError(401, "UNAUTHORIZED", title, detail=detail)


class SupabaseAuth:
    def __init__(
        self,
        url: str,
        service_key: str,
        *,
        jwt_secret: str = "",
        transport: httpx.BaseTransport | None = None,
        timeout_s: float = 15.0,
    ) -> None:
        self.base = url.rstrip("/") + "/auth/v1"
        self.issuer = self.base
        self.jwt_secret = jwt_secret
        self._client = httpx.Client(transport=transport, timeout=timeout_s)
        self._admin_headers = {"apikey": service_key, "Authorization": f"Bearer {service_key}"}
        self._keys: dict[str, jwt.PyJWK] = {}
        self._keys_at = 0.0
        self._lock = threading.Lock()

    # Token verification -------------------------------------------------------------------

    def _load_keys(self, force: bool = False) -> dict[str, jwt.PyJWK]:
        with self._lock:
            fresh = time.monotonic() - self._keys_at < _JWKS_TTL_S
            if self._keys and fresh and not force:
                return self._keys
            try:
                response = self._client.get(f"{self.base}/.well-known/jwks.json")
                response.raise_for_status()
                keys = response.json().get("keys", [])
            except (httpx.HTTPError, ValueError):
                if self._keys:
                    return self._keys
                raise APIError(503, "INTERNAL", "Sign-in is unavailable", retryable=True) from None
            self._keys = {
                str(key.get("kid")): jwt.PyJWK(key)
                for key in keys
                if key.get("kty") in {"EC", "RSA"}
            }
            self._keys_at = time.monotonic()
            return self._keys

    def verify(self, token: str) -> AuthClaims:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError:
            raise _unauthorized() from None
        algorithm = str(header.get("alg", ""))
        options: Any = {"require": ["exp", "sub", "aud", "iss"]}
        # Supabase's clock and this server's differ by a little; a fresh token's iat can be
        # a second ahead of ours. Allow a minute either way.
        leeway = 60
        try:
            if algorithm == "HS256":
                if not self.jwt_secret:
                    raise _unauthorized()
                payload = jwt.decode(
                    token,
                    self.jwt_secret,
                    algorithms=["HS256"],
                    audience="authenticated",
                    issuer=self.issuer,
                    options=options,
                    leeway=leeway,
                )
            elif algorithm in {"ES256", "RS256"}:
                kid = str(header.get("kid", ""))
                key = self._load_keys().get(kid) or self._load_keys(force=True).get(kid)
                if key is None:
                    raise _unauthorized()
                payload = jwt.decode(
                    token,
                    key.key,
                    algorithms=[algorithm],
                    audience="authenticated",
                    issuer=self.issuer,
                    options=options,
                    leeway=leeway,
                )
            else:
                raise _unauthorized()
        except jwt.PyJWTError:
            raise _unauthorized() from None

        subject = payload.get("sub")
        if not isinstance(subject, str) or not subject or payload.get("role") != "authenticated":
            raise _unauthorized()
        app_metadata = payload.get("app_metadata") or {}
        user_metadata = payload.get("user_metadata") or {}
        email = str(payload.get("email") or "").strip().lower()
        name = str(user_metadata.get("display_name") or "").strip()
        role = app_metadata.get(ROLE_CLAIM) if isinstance(app_metadata, dict) else None
        return AuthClaims(
            user_id=subject,
            email=email,
            display_name=name or (email.split("@", 1)[0] if email else "Learner"),
            app_role=str(role) if role in {"player", "admin"} else None,
        )

    # Admin API (service-role key) -----------------------------------------------------------

    def _admin(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        try:
            return self._client.request(
                method, f"{self.base}/admin{path}", headers=self._admin_headers, **kwargs
            )
        except httpx.HTTPError:
            raise APIError(
                503, "INTERNAL", "Supabase Auth is unavailable", retryable=True
            ) from None

    def create_user(self, *, email: str, password: str, display_name: str, role: str) -> str:
        """Create a confirmed account that MobiClues accepts. Returns the Supabase user id."""
        response = self._admin(
            "POST",
            "/users",
            json={
                "email": email,
                "password": password,
                "email_confirm": True,
                "user_metadata": {"display_name": display_name},
                "app_metadata": {ROLE_CLAIM: role},
            },
        )
        if response.status_code in (200, 201):
            return str(response.json()["id"])
        body = _json(response)
        code = str(body.get("error_code") or body.get("code") or "")
        message = str(body.get("msg") or body.get("message") or body.get("error_description") or "")
        if response.status_code == 422 and ("exists" in code or "registered" in message.lower()):
            raise APIError(422, "VALIDATION_ERROR", "That email is already registered")
        if response.status_code in (400, 422):
            raise APIError(422, "VALIDATION_ERROR", message or "Supabase Auth refused that account")
        raise APIError(502, "INTERNAL", f"Supabase Auth returned {response.status_code}")

    def find_user(self, email: str) -> dict[str, Any] | None:
        wanted = email.strip().lower()
        for page in range(1, 51):
            response = self._admin("GET", "/users", params={"page": page, "per_page": 200})
            if response.status_code != 200:
                raise APIError(502, "INTERNAL", f"Supabase Auth returned {response.status_code}")
            users = _json(response).get("users", [])
            for user in users:
                if str(user.get("email", "")).lower() == wanted:
                    return dict(user)
            if len(users) < 200:
                return None
        return None

    def set_role(self, user_id: str, role: str) -> None:
        response = self._admin(
            "PUT", f"/users/{user_id}", json={"app_metadata": {ROLE_CLAIM: role}}
        )
        if response.status_code != 200:
            raise APIError(502, "INTERNAL", f"Supabase Auth returned {response.status_code}")

    def close(self) -> None:
        self._client.close()


def _json(response: httpx.Response) -> dict[str, Any]:
    try:
        body = response.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


_lock = threading.Lock()
_clients: dict[tuple[str, str, str], SupabaseAuth] = {}
# Tests replace this to answer for a fake Supabase Auth.
transport_factory: Callable[[str], httpx.BaseTransport | None] = lambda url: None  # noqa: E731


def auth_configured(settings: Settings) -> bool:
    return bool(settings.supabase_url and settings.supabase_service_role_key)


def get_auth() -> SupabaseAuth:
    settings = get_settings()
    if not auth_configured(settings):
        raise APIError(
            503,
            "INTERNAL",
            "Sign-in is not configured",
            detail="Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY on the server.",
        )
    key = (settings.supabase_url, settings.supabase_service_role_key, settings.supabase_jwt_secret)
    with _lock:
        client = _clients.get(key)
        if client is None:
            client = SupabaseAuth(
                settings.supabase_url,
                settings.supabase_service_role_key,
                jwt_secret=settings.supabase_jwt_secret,
                transport=transport_factory(settings.supabase_url),
            )
            _clients[key] = client
        return client


def reset_auth_clients() -> None:
    with _lock:
        for client in _clients.values():
            client.close()
        _clients.clear()
