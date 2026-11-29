import json

from app.db.models import Session as SessionRow
from app.db.session import get_engine
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.test_capture import _post, _ready


def test_fusion_keeps_both_parents_and_replays(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client, session_id = _ready(tmp_path, monkeypatch)
    first = _post(client, session_id, "11111111-1111-4111-8111-111111111111", '"1"')
    second = _post(client, session_id, "22222222-2222-4222-8222-222222222222", '"2"')
    assert first.status_code == 200
    assert second.status_code == 200
    left = first.json()["item"]["id"]
    right = second.json()["item"]["id"]
    key = "33333333-3333-4333-8333-333333333333"
    fused = client.post(
        f"/v1/sessions/{session_id}/turns/fusion",
        json={"item_a_id": left, "item_b_id": right},
        headers={"Idempotency-Key": key, "If-Match": '"3"'},
    )
    assert fused.status_code == 200, fused.text
    body = fused.json()
    assert body["item"]["origin"] == "fusion"
    assert body["item"]["parents"] == [left, right]
    assert body["item"]["image_url"].endswith("/image")
    replay = client.post(
        f"/v1/sessions/{session_id}/turns/fusion",
        json={"item_a_id": left, "item_b_id": right},
        headers={"Idempotency-Key": key, "If-Match": '"3"'},
    )
    assert replay.headers["Idempotent-Replay"] == "true"
    assert replay.json()["item"]["id"] == body["item"]["id"]
    version = body["session"]["version"]
    with Session(get_engine()) as database:
        row = database.get(SessionRow, session_id)
        assert row is not None
        row.round_no = row.fusion_round or row.round_no
        database.commit()
    limited = client.post(
        f"/v1/sessions/{session_id}/turns/fusion",
        json={"item_a_id": left, "item_b_id": right},
        headers={
            "Idempotency-Key": "44444444-4444-4444-8444-444444444444",
            "If-Match": f'"{version}"',
        },
    )
    assert limited.status_code == 429
    assert limited.json()["code"] == "FUSION_LIMIT"
    assert json.dumps(body["item"]["parents"])
    assert isinstance(client, TestClient)
