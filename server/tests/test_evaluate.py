from tests.test_capture import _post, _ready


def test_an_attached_item_gets_a_new_score(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client, session_id = _ready(tmp_path, monkeypatch)
    captured = _post(client, session_id, "11111111-1111-4111-8111-111111111111", '"1"')
    assert captured.status_code == 200
    item_id = captured.json()["item"]["id"]
    evaluated = client.post(
        f"/v1/sessions/{session_id}/turns/evaluate",
        json={"item_id": item_id, "text": "It looks like it holds food."},
        headers={
            "Idempotency-Key": "55555555-5555-4555-8555-555555555555",
            "If-Match": '"2"',
        },
    )
    assert evaluated.status_code == 200, evaluated.text
    body = evaluated.json()
    assert body["item"]["id"] == item_id
    assert body["session"]["version"] == 3
    assert body["clue"]["text"]
    assert any(message["role"] == "user" for message in body["messages"])
