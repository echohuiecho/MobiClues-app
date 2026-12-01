"""Supabase Auth: the phone signs in with email + password; the server verifies its tokens."""

from __future__ import annotations

from app.config import reset_settings
from app.core.players import ensure_bootstrap_admin
from app.db.session import get_engine, reset_engine
from app.main import app
from fastapi.testclient import TestClient
from scripts.seed import upgrade_database
from sqlalchemy.orm import Session

from tests.auth_support import FAKE_AUTH, sign_in


def _client(tmp_path, monkeypatch, name: str = "auth.db") -> TestClient:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / name}")
    reset_settings()
    reset_engine()
    upgrade_database()
    return TestClient(app)


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_a_supabase_token_becomes_a_player_on_first_use(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client = _client(tmp_path, monkeypatch)
    user_id = FAKE_AUTH.add_user("ada@example.com", "Ada")
    token = FAKE_AUTH.token_for(user_id)
    first = client.get("/v1/auth/me", headers=_bearer(token))
    again = client.get("/v1/auth/me", headers=_bearer(token))
    assert first.status_code == 200, first.text
    assert first.json()["id"] == user_id == again.json()["id"]
    assert first.json()["display_name"] == "Ada"
    assert first.json()["role"] == "user"
    assert len(first.json()["friend_code"]) == 6
    assert first.json()["friend_code"] == again.json()["friend_code"]


def test_bad_tokens_are_refused(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client = _client(tmp_path, monkeypatch)
    user_id = FAKE_AUTH.add_user("ada@example.com", "Ada")
    expired = FAKE_AUTH.token_for(user_id, expires_in=-120)
    wrong_issuer = FAKE_AUTH.token_for(user_id, issuer="https://other.supabase.co/auth/v1")
    for headers in ({}, _bearer("not-a-jwt"), _bearer(expired), _bearer(wrong_issuer)):
        response = client.get("/v1/auth/me", headers=headers)
        assert response.status_code == 401, headers
        assert response.json()["code"] == "UNAUTHORIZED"


def test_a_self_signed_up_account_is_not_a_player(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Someone who signs up with the public anon key has no mobiclues role and is refused."""
    client = _client(tmp_path, monkeypatch)
    stranger = FAKE_AUTH.add_user("stranger@example.com", "Stranger", role=None)
    response = client.get("/v1/auth/me", headers=_bearer(FAKE_AUTH.token_for(stranger)))
    assert response.status_code == 401
    assert response.json()["title"] == "This account is not a MobiClues learner"
    # An email the server lists as admin is let in even without the claim.
    monkeypatch.setenv("MOBICLUES_ADMIN_EMAILS", "stranger@example.com")
    reset_settings()
    response = client.get("/v1/auth/me", headers=_bearer(FAKE_AUTH.token_for(stranger)))
    assert response.status_code == 200
    assert response.json()["role"] == "admin"


def test_a_token_from_a_slightly_faster_clock_is_accepted(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Supabase's clock can be a second ahead of the server's; a fresh token must still work."""
    client = _client(tmp_path, monkeypatch)
    user_id = FAKE_AUTH.add_user("ada@example.com", "Ada")
    ahead = FAKE_AUTH.token_for(user_id, skew=5)
    assert client.get("/v1/auth/me", headers=_bearer(ahead)).status_code == 200
    expired = FAKE_AUTH.token_for(user_id, expires_in=-120)
    assert client.get("/v1/auth/me", headers=_bearer(expired)).status_code == 401


def test_the_signing_keys_are_cached(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client = _client(tmp_path, monkeypatch)
    user_id = FAKE_AUTH.add_user("ada@example.com", "Ada")
    for _ in range(5):
        assert (
            client.get("/v1/auth/me", headers=_bearer(FAKE_AUTH.token_for(user_id))).status_code
            == 200
        )
    assert FAKE_AUTH.jwks_calls == 1


def test_consent_is_recorded_for_the_signed_in_player(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client = _client(tmp_path, monkeypatch, "consent.db")
    signed = sign_in(client, json={"device_id": "consent", "display_name": "Explorer"})
    headers = _bearer(signed.json()["token"])
    assert signed.json()["user"]["consented_at"] is None
    assert client.post("/v1/consent", headers=headers).status_code == 204
    assert client.get("/v1/auth/me", headers=headers).json()["consented_at"] is not None


def test_the_old_sign_ins_are_retired(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client = _client(tmp_path, monkeypatch)
    device = client.post("/v1/auth/device", json={"device_id": "d", "display_name": "E"})
    login = client.post("/v1/auth/login", json={"display_name": "Ada", "password": "secret1"})
    for response in (device, login):
        assert response.status_code == 410
        assert response.json()["code"] == "GONE"


def test_an_admin_creates_a_player_who_can_then_sign_in(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client = _client(tmp_path, monkeypatch)
    admin = sign_in(client, json={"device_id": "admin", "display_name": "Ada"}, role="admin")
    assert admin.json()["user"]["role"] == "admin"
    headers = _bearer(admin.json()["token"])
    body = {"display_name": "Bo", "email": "Bo@Example.com", "password": "harbour-key"}
    created = client.post("/v1/admin/users", json=body, headers=headers)
    assert created.status_code == 201, created.text
    player = created.json()
    assert player["display_name"] == "Bo"
    assert player["role"] == "user"
    stored = FAKE_AUTH.users[player["id"]]
    assert stored["email"] == "bo@example.com"
    assert stored["app_metadata"] == {"mobiclues": "player"}
    assert stored["password"] == "harbour-key"

    again = client.post("/v1/admin/users", json=body, headers=headers)
    assert again.status_code == 422
    assert again.json()["title"] == "That email is already registered"
    short = client.post(
        "/v1/admin/users",
        json={"display_name": "Cy", "email": "cy@example.com", "password": "12"},
        headers=headers,
    )
    assert short.status_code == 422

    # The new player signs in on the phone and lands on the same row.
    me = client.get("/v1/auth/me", headers=_bearer(FAKE_AUTH.token_for(player["id"])))
    assert me.status_code == 200
    assert me.json()["friend_code"] == player["friend_code"]

    as_player = client.post(
        "/v1/admin/users",
        json={"display_name": "Di", "email": "di@example.com", "password": "harbour-key"},
        headers=_bearer(FAKE_AUTH.token_for(player["id"])),
    )
    assert as_player.status_code == 403


def test_the_first_admin_is_created_from_the_environment(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client = _client(tmp_path, monkeypatch)
    monkeypatch.setenv("MOBICLUES_ADMIN_EMAIL", "Owner@Example.com")
    monkeypatch.setenv("MOBICLUES_ADMIN_PASSWORD", "harbour-key")
    monkeypatch.setenv("MOBICLUES_ADMIN_NAME", "Owner")
    reset_settings()
    with Session(get_engine()) as db:
        ensure_bootstrap_admin(db)
        ensure_bootstrap_admin(db)  # a second start changes nothing
    owners = [u for u in FAKE_AUTH.users.values() if u["email"] == "owner@example.com"]
    assert len(owners) == 1
    assert owners[0]["app_metadata"] == {"mobiclues": "admin"}
    me = client.get("/v1/auth/me", headers=_bearer(FAKE_AUTH.token_for(owners[0]["id"])))
    assert me.json()["role"] == "admin"
    assert me.json()["display_name"] == "Owner"


def test_an_existing_account_is_promoted_not_replaced(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _client(tmp_path, monkeypatch)
    user_id = FAKE_AUTH.add_user("owner@example.com", "Owner", role="player")
    FAKE_AUTH.users[user_id]["password"] = "kept"
    monkeypatch.setenv("MOBICLUES_ADMIN_EMAIL", "owner@example.com")
    monkeypatch.setenv("MOBICLUES_ADMIN_PASSWORD", "ignored-new-password")
    reset_settings()
    with Session(get_engine()) as db:
        ensure_bootstrap_admin(db)
    assert FAKE_AUTH.users[user_id]["app_metadata"]["mobiclues"] == "admin"
    assert FAKE_AUTH.users[user_id]["password"] == "kept"
