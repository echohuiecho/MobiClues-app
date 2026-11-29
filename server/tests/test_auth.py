from app.api.auth import ensure_bootstrap_admin
from app.config import get_settings, reset_settings
from app.core.security import read_user_id
from app.db.session import get_engine, reset_engine
from app.main import app
from fastapi.testclient import TestClient
from scripts.seed import upgrade_database
from sqlalchemy.orm import Session


def _boot(tmp_path, monkeypatch, name: str) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / name}")
    monkeypatch.setenv("MOBICLUES_ADMIN_NAME", "Ada")
    monkeypatch.setenv("MOBICLUES_ADMIN_PASSWORD", "harbour-key")
    monkeypatch.delenv("MOBICLUES_ADMIN_FRIEND_CODES", raising=False)
    reset_settings()
    reset_engine()
    upgrade_database()
    with Session(get_engine()) as database:
        ensure_bootstrap_admin(database)


def test_a_device_signs_in_and_returns(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'auth.db'}")
    reset_settings()
    reset_engine()
    upgrade_database()
    client = TestClient(app)
    body = {
        "device_id": "7E3B1C4A-9F20-4D6E-8A11-2B5C6D7E8F90",
        "display_name": "Explorer",
    }
    first = client.post("/v1/auth/device", json=body)
    again = client.post("/v1/auth/device", json=body)
    assert first.status_code == 200
    assert again.status_code == 200
    assert first.json()["user"]["id"] == again.json()["user"]["id"]
    assert len(first.json()["user"]["friend_code"]) == 6
    user_id = read_user_id(first.json()["token"], get_settings().jwt_secret)
    assert user_id == first.json()["user"]["id"]


def test_consent_is_recorded_for_the_signed_in_device(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'consent.db'}")
    reset_settings()
    reset_engine()
    upgrade_database()
    client = TestClient(app)
    refused = client.post("/v1/consent")
    assert refused.status_code == 401
    assert refused.json()["code"] == "UNAUTHORIZED"
    signed = client.post(
        "/v1/auth/device",
        json={"device_id": "device-1", "display_name": "Explorer"},
    )
    accepted = client.post(
        "/v1/consent",
        headers={"Authorization": f"Bearer {signed.json()['token']}"},
    )
    assert accepted.status_code == 204


def test_a_name_and_password_sign_in(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _boot(tmp_path, monkeypatch, "login.db")
    client = TestClient(app)
    signed = client.post(
        "/v1/auth/login",
        json={"display_name": "  ada ", "password": "harbour-key"},
    )
    assert signed.status_code == 200, signed.text
    assert signed.json()["user"]["role"] == "admin"
    assert "password" not in signed.json()["user"]
    again = client.post("/v1/auth/login", json={"display_name": "Ada", "password": "harbour-key"})
    assert again.json()["user"]["id"] == signed.json()["user"]["id"]
    me = client.get("/v1/auth/me", headers={"Authorization": f"Bearer {signed.json()['token']}"})
    assert me.status_code == 200
    assert me.json()["display_name"] == "Ada"
    wrong = client.post("/v1/auth/login", json={"display_name": "Ada", "password": "nope"})
    missing = client.post(
        "/v1/auth/login",
        json={"display_name": "Nobody", "password": "harbour-key"},
    )
    assert wrong.status_code == missing.status_code == 401
    assert wrong.json()["code"] == missing.json()["code"] == "UNAUTHORIZED"
    assert wrong.json()["title"] == missing.json()["title"]
    monkeypatch.setenv("MOBICLUES_ADMIN_PASSWORD", "a-new-secret")
    reset_settings()
    with Session(get_engine()) as database:
        ensure_bootstrap_admin(database)
    kept = client.post("/v1/auth/login", json={"display_name": "Ada", "password": "harbour-key"})
    assert kept.status_code == 200


def test_an_admin_creates_a_player_and_a_player_cannot(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _boot(tmp_path, monkeypatch, "players.db")
    client = TestClient(app)
    admin = client.post("/v1/auth/login", json={"display_name": "Ada", "password": "harbour-key"})
    token = admin.json()["token"]
    created = client.post(
        "/v1/admin/users",
        headers={"Authorization": f"Bearer {token}"},
        json={"display_name": "Bo", "password": "tea-cup"},
    )
    assert created.status_code == 201, created.text
    assert created.json()["role"] == "user"
    assert "password" not in created.json()
    duplicate = client.post(
        "/v1/admin/users",
        headers={"Authorization": f"Bearer {token}"},
        json={"display_name": "bo", "password": "other"},
    )
    assert duplicate.status_code == 422
    player = client.post("/v1/auth/login", json={"display_name": "Bo", "password": "tea-cup"})
    assert player.status_code == 200
    refused = client.post(
        "/v1/admin/users",
        headers={"Authorization": f"Bearer {player.json()['token']}"},
        json={"display_name": "Cara", "password": "nope"},
    )
    assert refused.status_code == 403
    assert refused.json()["code"] == "FORBIDDEN"
