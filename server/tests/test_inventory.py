from app.config import reset_settings
from app.db.session import reset_engine
from app.main import app
from fastapi.testclient import TestClient
from scripts.seed import seed

from tests.auth_support import sign_in
from tests.test_capture import _jpeg, _post, _ready


def test_inventory_lists_the_newest_item_first(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client, session_id = _ready(tmp_path, monkeypatch)
    first = _post(client, session_id, "11111111-1111-4111-8111-111111111111", '"1"')
    second = _post(client, session_id, "22222222-2222-4222-8222-222222222222", '"2"')
    assert first.status_code == 200
    assert second.status_code == 200
    page = client.get("/v1/inventory")
    assert page.status_code == 200
    ids = [item["id"] for item in page.json()["items"]]
    assert ids[0] == second.json()["item"]["id"]
    assert ids[1] == first.json()["item"]["id"]
    assert page.json()["items"][0]["score"]["tier"] in {"N", "R", "SR", "SSR", "UR"}
    detail = client.get(f"/v1/items/{second.json()['item']['id']}")
    assert detail.status_code == 200
    assert detail.json()["scores"]
    assert detail.json()["parent_items"] == []
    image = client.get(f"/v1/items/{second.json()['item']['id']}/image")
    assert image.status_code == 200
    assert image.content.startswith(b"\xff\xd8")
    cached = client.get(
        f"/v1/items/{second.json()['item']['id']}/image",
        headers={"If-None-Match": image.headers["ETag"]},
    )
    assert cached.status_code == 304


def test_discarding_an_item_removes_it_from_the_inventory(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client, session_id = _ready(tmp_path, monkeypatch)
    captured = _post(client, session_id, "33333333-3333-4333-8333-333333333333", '"1"')
    assert captured.status_code == 200
    item_id = captured.json()["item"]["id"]
    removed = client.delete(f"/v1/items/{item_id}")
    assert removed.status_code == 204
    again = client.delete(f"/v1/items/{item_id}")
    assert again.status_code == 204
    page = client.get("/v1/inventory")
    assert page.status_code == 200
    assert page.json()["items"] == []
    detail = client.get(f"/v1/items/{item_id}")
    assert detail.status_code == 403
    assert detail.json()["code"] == "ITEM_NOT_OWNED"
    image = client.get(f"/v1/items/{item_id}/image")
    assert image.status_code == 403


def test_discarding_an_item_cancels_open_trades(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import json

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'discard-trade.db'}")
    monkeypatch.setenv("MOBICLUES_BLOB_DIR", str(tmp_path / "blobs"))
    reset_settings()
    reset_engine()
    seed()
    client = TestClient(app)

    def _player(device: str) -> dict[str, str]:
        signed = sign_in(
            client,
            json={"device_id": device, "display_name": device},
        )
        headers = {"Authorization": f"Bearer {signed.json()['token']}"}
        assert client.post("/v1/consent", headers=headers).status_code == 204
        started = client.post(
            "/v1/sessions",
            json={"theme": "food-culture"},
            headers={**headers, "Idempotency-Key": f"{device}-session"},
        )
        assert started.status_code == 201
        meta = {
            "exif_stripped": True,
            "faces_checked": True,
            "faces_found": 0,
            "pii_checked": True,
            "client_version": "1.0.0",
            "sanitize_ms": 1,
        }
        captured = client.post(
            f"/v1/sessions/{started.json()['id']}/turns/capture",
            files={"image": ("mug.jpg", _jpeg(), "image/jpeg")},
            data={"meta": json.dumps(meta)},
            headers={**headers, "Idempotency-Key": f"{device}-capture", "If-Match": '"1"'},
        )
        assert captured.status_code == 200
        return {
            "headers": headers,
            "friend": signed.json()["user"]["friend_code"],
            "item": captured.json()["item"]["id"],
        }

    left = _player("discard-a")
    right = _player("discard-b")
    offered = client.post(
        "/v1/trades",
        json={
            "to_friend_code": right["friend"],
            "offered_item_id": left["item"],
            "requested_item_id": right["item"],
        },
        headers={**left["headers"], "Idempotency-Key": "discard-trade-1"},
    )
    assert offered.status_code == 201
    trade_id = offered.json()["id"]
    removed = client.delete(f"/v1/items/{left['item']}", headers=left["headers"])
    assert removed.status_code == 204
    listed = client.get("/v1/trades", headers=left["headers"])
    assert listed.status_code == 200
    trade = next(row for row in listed.json()["trades"] if row["id"] == trade_id)
    assert trade["status"] == "cancelled"
