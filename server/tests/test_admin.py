import io
from pathlib import Path

from app.config import get_settings, reset_settings
from app.db.models import AICall
from app.db.models import Session as SessionRow
from app.db.session import get_engine, reset_engine
from app.main import app
from fastapi.testclient import TestClient
from PIL import Image
from scripts.seed import upgrade_database
from sqlalchemy import select
from sqlalchemy.orm import Session


def _jpeg() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (32, 32), (30, 60, 90)).save(buffer, format="JPEG")
    return buffer.getvalue()


def _use_mock_models(monkeypatch, codes: set[str], blob_dir: Path) -> None:  # type: ignore[no-untyped-def]
    current = get_settings()
    forced = current.model_copy(
        update={
            "admin_friend_codes": codes,
            "providers": {**current.providers, "author": "mock", "image": "mock"},
            "blob_dir": blob_dir,
        }
    )
    monkeypatch.setattr("app.api.admin.get_settings", lambda: forced)
    monkeypatch.setattr("app.api.auth.get_settings", lambda: forced)
    monkeypatch.setattr("app.api.sessions.get_settings", lambda: forced)


def _client(tmp_path, monkeypatch, *, admin: bool) -> tuple[TestClient, str]:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'admin.db'}")
    monkeypatch.delenv("MOBICLUES_ADMIN_FRIEND_CODES", raising=False)
    reset_settings()
    reset_engine()
    upgrade_database()
    client = TestClient(app)
    signed = client.post(
        "/v1/auth/device",
        json={"device_id": "admin-device", "display_name": "Ada"},
    )
    assert signed.status_code == 200
    code = signed.json()["user"]["friend_code"]
    _use_mock_models(monkeypatch, {code} if admin else set(), tmp_path / "blobs")
    signed = client.post(
        "/v1/auth/device",
        json={"device_id": "admin-device", "display_name": "Ada"},
    )
    client.headers["Authorization"] = f"Bearer {signed.json()['token']}"
    return client, signed.json()["user"]["role"]


def test_a_friend_code_in_the_environment_grants_admin(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'roles.db'}")
    monkeypatch.setenv("MOBICLUES_ADMIN_FRIEND_CODES", "")
    reset_settings()
    reset_engine()
    upgrade_database()
    client = TestClient(app)
    body = {"device_id": "role-device", "display_name": "Ada"}
    first = client.post("/v1/auth/device", json=body)
    assert first.json()["user"]["role"] == "user"
    monkeypatch.setenv("MOBICLUES_ADMIN_FRIEND_CODES", first.json()["user"]["friend_code"])
    reset_settings()
    second = client.post("/v1/auth/device", json=body)
    assert second.json()["user"]["role"] == "admin"
    monkeypatch.setenv("MOBICLUES_ADMIN_FRIEND_CODES", "")
    reset_settings()
    third = client.post("/v1/auth/device", json=body)
    assert third.json()["user"]["role"] == "user"


def test_a_user_is_refused_every_admin_route(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client, role = _client(tmp_path, monkeypatch, admin=False)
    assert role == "user"
    calls = [
        client.get("/v1/admin/artifacts"),
        client.get("/v1/admin/artifacts/harbour-tea-caddy"),
        client.post("/v1/admin/artifacts", json={"criteria": "a cafe tin"}),
        client.patch("/v1/admin/artifacts/harbour-tea-caddy", json={"name_en": "Tin"}),
        client.put(
            "/v1/admin/artifacts/harbour-tea-caddy/image",
            files={"image": ("tin.jpg", _jpeg(), "image/jpeg")},
        ),
        client.post(
            "/v1/admin/artifacts/harbour-tea-caddy/image/link",
            json={"url": "https://example.com/tin.jpg"},
        ),
        client.post("/v1/admin/artifacts/harbour-tea-caddy/image/generate", json={}),
        client.post("/v1/admin/artifacts/harbour-tea-caddy/publish"),
        client.delete("/v1/admin/artifacts/harbour-tea-caddy"),
        client.post(
            "/v1/admin/users",
            json={"display_name": "New player", "password": "secret"},
        ),
    ]
    assert [call.status_code for call in calls] == [403] * len(calls)
    assert {call.json()["code"] for call in calls} == {"FORBIDDEN"}


def test_an_admin_drafts_reviews_and_publishes(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client, role = _client(tmp_path, monkeypatch, admin=True)
    assert role == "admin"
    created = client.post("/v1/admin/artifacts", json={"criteria": "a cafe tin for dried leaves"})
    assert created.status_code == 201, created.text
    draft = created.json()
    assert draft["status"] == "draft"
    assert draft["name_en"] == "Harbour tea caddy"
    assert draft["has_image"] is False
    with Session(get_engine()) as database:
        call = database.scalar(select(AICall).where(AICall.agent == "author"))
        assert call is not None
        assert call.turn_id is None
        assert call.outcome == "ok"
    missing = client.post(f"/v1/admin/artifacts/{draft['id']}/publish")
    assert missing.status_code == 422
    assert "image" in missing.json()["title"].lower()
    named = client.patch(
        f"/v1/admin/artifacts/{draft['id']}",
        json={"clue_ladder": ["Harbour tea caddy", "two", "three", "four", "five"]},
    )
    assert named.status_code == 200
    uploaded = client.put(
        f"/v1/admin/artifacts/{draft['id']}/image",
        files={"image": ("tin.jpg", _jpeg(), "image/jpeg")},
    )
    assert uploaded.status_code == 200
    assert uploaded.json()["has_image"] is True
    named_publish = client.post(f"/v1/admin/artifacts/{draft['id']}/publish")
    assert named_publish.status_code == 200, named_publish.text
    hidden = "".join(named_publish.json()["clue_ladder"]).casefold()
    assert "harbour" not in hidden
    assert "caddy" not in hidden
    short = client.patch(
        f"/v1/admin/artifacts/{draft['id']}",
        json={
            "clue_ladder": draft["clue_ladder"],
            "summary": "Too short to publish.",
        },
    )
    assert short.status_code == 200
    brief = client.post(f"/v1/admin/artifacts/{draft['id']}/publish")
    assert brief.status_code == 422
    assert "60" in brief.json()["title"]
    restored = client.patch(
        f"/v1/admin/artifacts/{draft['id']}",
        json={"summary": draft["summary"]},
    )
    assert restored.status_code == 200
    published = client.post(f"/v1/admin/artifacts/{draft['id']}/publish")
    assert published.status_code == 200
    assert published.json()["status"] == "published"
    removed = client.delete(f"/v1/admin/artifacts/{draft['id']}")
    assert removed.status_code == 204
    assert client.get(f"/v1/admin/artifacts/{draft['id']}").status_code == 404


def test_a_draft_is_not_played_and_a_face_is_refused(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client, _role = _client(tmp_path, monkeypatch, admin=True)

    class Seeing:
        def scores(self, image: object) -> list[float]:
            del image
            return [1.0]

    created = client.post("/v1/admin/artifacts", json={"criteria": "a cafe tin"})
    draft_id = created.json()["id"]
    app.state.face_finder = Seeing()
    try:
        refused = client.put(
            f"/v1/admin/artifacts/{draft_id}/image",
            files={"image": ("tin.jpg", _jpeg(), "image/jpeg")},
        )
        assert refused.status_code == 422
        assert refused.json()["code"] == "FACE_DETECTED"
    finally:
        del app.state.face_finder
    assert client.post("/v1/consent").status_code == 204
    started = client.post(
        "/v1/sessions",
        json={},
        headers={"Idempotency-Key": "44444444-4444-4444-8444-444444444444"},
    )
    assert started.status_code == 422
    with Session(get_engine()) as database:
        assert database.scalar(select(SessionRow.id)) is None


def test_a_link_can_supply_the_image(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client, _role = _client(tmp_path, monkeypatch, admin=True)
    created = client.post("/v1/admin/artifacts", json={"criteria": "a cafe tin"})
    draft_id = created.json()["id"]
    picture = _jpeg()

    async def fetch(url: str, **_kwargs: object) -> bytes:
        assert url.startswith("https://")
        return picture

    monkeypatch.setattr("app.api.admin.fetch_public_image", fetch)
    linked = client.post(
        f"/v1/admin/artifacts/{draft_id}/image/link",
        json={"url": "https://example.com/tin.jpg"},
    )
    assert linked.status_code == 200
    assert linked.json()["has_image"] is True
    shown = client.get(f"/v1/artifacts/{draft_id}/image")
    assert shown.status_code == 200
    assert shown.headers["content-type"] == "image/jpeg"
