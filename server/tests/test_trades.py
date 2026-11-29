import json
from datetime import UTC, datetime

from app.config import reset_settings
from app.core.ids import uuid7
from app.db.models import Item as ItemRow
from app.db.models import User
from app.db.session import get_engine, reset_engine
from app.main import app
from fastapi.testclient import TestClient
from scripts.seed import seed
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.auth_support import sign_in
from tests.test_capture import _jpeg


def _auth(client: TestClient, device: str) -> dict[str, str]:
    signed = sign_in(client, json={"device_id": device, "display_name": device})
    token = signed.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.post("/v1/consent", headers=headers).status_code == 204
    started = client.post(
        "/v1/sessions",
        json={"theme": "food-culture"},
        headers={**headers, "Idempotency-Key": f"{device}-session"},
    )
    assert started.status_code == 201, started.text
    captured = _post_as(client, started.json()["id"], headers, f"{device}-capture", '"1"')
    assert captured.status_code == 200, captured.text
    return {
        "headers": headers,
        "friend": signed.json()["user"]["friend_code"],
        "item": captured.json()["item"]["id"],
    }


def _post_as(
    client: TestClient,
    session_id: str,
    headers: dict[str, str],
    key: str,
    match: str,
) -> object:
    meta = {
        "exif_stripped": True,
        "faces_checked": True,
        "faces_found": 0,
        "pii_checked": True,
        "client_version": "1.0.0",
        "sanitize_ms": 1,
    }
    return client.post(
        f"/v1/sessions/{session_id}/turns/capture",
        files={"image": ("mug.jpg", _jpeg(), "image/jpeg")},
        data={"meta": json.dumps(meta)},
        headers={**headers, "Idempotency-Key": key, "If-Match": match},
    )


def test_an_offer_swaps_once(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'trades.db'}")
    monkeypatch.setenv("MOBICLUES_BLOB_DIR", str(tmp_path / "blobs"))
    reset_settings()
    reset_engine()
    seed()
    client = TestClient(app)
    left = _auth(client, "player-a")
    right = _auth(client, "player-b")
    offered = client.post(
        "/v1/trades",
        json={
            "to_friend_code": right["friend"],
            "offered_item_id": left["item"],
            "requested_item_id": right["item"],
        },
        headers={**left["headers"], "Idempotency-Key": "trade-key-1"},
    )
    assert offered.status_code == 201, offered.text
    assert offered.json()["offered_title"]
    assert offered.json()["requested_title"]
    trade_id = offered.json()["id"]
    accepted = client.post(
        f"/v1/trades/{trade_id}/accept",
        headers={**right["headers"], "Idempotency-Key": "trade-accept-1"},
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["status"] == "accepted"
    stale = client.post(
        f"/v1/trades/{trade_id}/accept",
        headers={**right["headers"], "Idempotency-Key": "trade-accept-2"},
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "TRADE_STALE"
    with Session(get_engine()) as database:
        offered_item = database.get(ItemRow, left["item"])
        requested_item = database.get(ItemRow, right["item"])
        assert offered_item is not None and requested_item is not None
        assert offered_item.owner_id == accepted.json()["to_user_id"]
        assert requested_item.owner_id == accepted.json()["from_user_id"]


def test_a_friend_code_lists_only_what_they_can_trade(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'trades.db'}")
    monkeypatch.setenv("MOBICLUES_BLOB_DIR", str(tmp_path / "blobs"))
    reset_settings()
    reset_engine()
    seed()
    client = TestClient(app)
    left = _auth(client, "player-a")
    right = _auth(client, "player-b")
    now = datetime.now(UTC)
    with Session(get_engine()) as database:
        owner = database.scalar(select(User).where(User.friend_code == right["friend"]))
        assert owner is not None
        discarded = ItemRow(
            id=uuid7(),
            owner_id=owner.id,
            origin="capture",
            title="Thrown Away",
            description="A discarded object that should not be tradable.",
            markings=[],
            materials=[],
            visual_features=[],
            image_sha256=None,
            parent_a_id=None,
            parent_b_id=None,
            created_turn_id=None,
            created_at=now,
            discarded_at=now,
        )
        database.add(discarded)
        database.commit()
        discarded_id = discarded.id
    listed = client.get(f"/v1/players/{right['friend']}/items", headers=left["headers"])
    assert listed.status_code == 200, listed.text
    body = listed.json()["items"]
    assert [item["id"] for item in body] == [right["item"]]
    assert set(body[0]) == {"id", "title"}
    assert body[0]["title"]
    assert discarded_id not in {item["id"] for item in body}
    missing = client.get("/v1/players/ZZZZZZ/items", headers=left["headers"])
    assert missing.status_code == 404
    assert missing.json()["code"] == "USER_NOT_FOUND"
    own = client.get(f"/v1/players/{left['friend'].lower()}/items", headers=left["headers"])
    assert own.status_code == 422
    assert own.json()["code"] == "VALIDATION_ERROR"


def test_a_gift_still_opens_without_a_return_item(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'trades.db'}")
    monkeypatch.setenv("MOBICLUES_BLOB_DIR", str(tmp_path / "blobs"))
    reset_settings()
    reset_engine()
    seed()
    client = TestClient(app)
    left = _auth(client, "player-a")
    right = _auth(client, "player-b")
    offered = client.post(
        "/v1/trades",
        json={"to_friend_code": right["friend"], "offered_item_id": left["item"]},
        headers={**left["headers"], "Idempotency-Key": "gift-key-1"},
    )
    assert offered.status_code == 201, offered.text
    body = offered.json()
    assert body["requested_item_id"] is None
    assert body["requested_title"] is None
    assert body["offered_title"]
    assert body["status"] == "open"
