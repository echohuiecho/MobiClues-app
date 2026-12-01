from app.config import reset_settings
from app.db.session import reset_engine
from app.main import app
from fastapi.testclient import TestClient
from scripts.seed import seed, upgrade_database

from tests.auth_support import sign_in


def _client(tmp_path, monkeypatch) -> TestClient:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'sessions.db'}")
    reset_settings()
    reset_engine()
    upgrade_database()
    seed()
    client = TestClient(app)
    signed = sign_in(
        client,
        json={"device_id": "device-session", "display_name": "Explorer"},
    )
    client.headers["Authorization"] = f"Bearer {signed.json()['token']}"
    return client


def test_one_active_session_and_consent(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client = _client(tmp_path, monkeypatch)
    key = {"Idempotency-Key": "11111111-1111-4111-8111-111111111111"}
    blocked = client.post("/v1/sessions", json={"theme": "food-culture"}, headers=key)
    assert blocked.status_code == 422
    assert blocked.json()["code"] == "VALIDATION_ERROR"
    assert client.post("/v1/consent").status_code == 204
    started = client.post("/v1/sessions", json={"theme": "food-culture"}, headers=key)
    assert started.status_code == 201
    body = started.json()
    assert body["status"] == "active"
    assert body["round_no"] == 1
    assert body["version"] == 1
    assert "artifact" not in body
    assert body["theme"] == "food-culture"
    assert body["current_clue"]["level"] == 1
    assert body["current_clue"]["text"]
    fetched = client.get(f"/v1/sessions/{body['id']}")
    assert fetched.json()["id"] == body["id"]
    again = client.post(
        "/v1/sessions",
        json={},
        headers={"Idempotency-Key": "22222222-2222-4222-8222-222222222222"},
    )
    assert again.status_code == 409
    assert again.json()["code"] == "SESSION_ACTIVE"
    assert again.json()["session_id"] == body["id"]
    ended = client.post(
        f"/v1/sessions/{body['id']}/end",
        headers={"Idempotency-Key": "88888888-8888-4888-8888-888888888888"},
    )
    assert ended.status_code == 200, ended.text
    assert ended.json()["artifact"]["name"]
    conflict_replay = client.post(
        "/v1/sessions",
        json={},
        headers={"Idempotency-Key": "22222222-2222-4222-8222-222222222222"},
    )
    assert conflict_replay.status_code == 409
    assert conflict_replay.headers["Idempotent-Replay"] == "true"
    assert conflict_replay.json() == again.json()
    assert client.get(f"/v1/sessions/{body['id']}").json()["status"] == "ended"
    replay = client.post("/v1/sessions", json={"theme": "food-culture"}, headers=key)
    assert replay.status_code == 201
    assert replay.headers["Idempotent-Replay"] == "true"
    assert replay.json()["id"] == body["id"]
    reused = client.post("/v1/sessions", json={"theme": "street-life"}, headers=key)
    assert reused.status_code == 422
    assert reused.json()["code"] == "IDEMPOTENCY_KEY_REUSED"


def test_an_easy_session_draws_from_the_easy_corpus(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from app.db.models import Artifact
    from app.db.models import Session as SessionRow
    from app.db.session import get_engine
    from sqlalchemy.orm import Session

    client = _client(tmp_path, monkeypatch)
    assert client.post("/v1/consent").status_code == 204
    started = client.post(
        "/v1/sessions",
        json={"theme": "craft-and-trade", "difficulty": "easy"},
        headers={"Idempotency-Key": "33333333-3333-4333-8333-333333333333"},
    )
    assert started.status_code == 201, started.text
    body = started.json()
    assert body["difficulty"] == "easy"
    assert body["theme"] == "craft-and-trade"
    with Session(get_engine()) as database:
        row = database.get(SessionRow, body["id"])
        assert row is not None
        artifact = database.get(Artifact, row.artifact_id)
        assert artifact is not None
        assert artifact.difficulty == "easy"
        assert artifact.theme == "craft-and-trade"
    ended = client.post(
        f"/v1/sessions/{body['id']}/end",
        headers={"Idempotency-Key": "44444444-4444-4444-8444-444444444444"},
    )
    assert ended.json()["artifact"]["difficulty"] == "easy"


def test_a_session_without_a_difficulty_stays_hard(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client = _client(tmp_path, monkeypatch)
    assert client.post("/v1/consent").status_code == 204
    started = client.post(
        "/v1/sessions",
        json={"theme": "street-life"},
        headers={"Idempotency-Key": "55555555-5555-4555-8555-555555555555"},
    )
    assert started.status_code == 201
    assert started.json()["difficulty"] == "hard"


def test_easy_does_not_fall_back_to_hard(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from app.db.models import Artifact
    from app.db.session import get_engine
    from sqlalchemy import delete
    from sqlalchemy.orm import Session

    client = _client(tmp_path, monkeypatch)
    with Session(get_engine()) as database:
        database.execute(delete(Artifact).where(Artifact.difficulty == "easy"))
        database.commit()
    assert client.post("/v1/consent").status_code == 204
    refused = client.post(
        "/v1/sessions",
        json={"theme": "food-culture", "difficulty": "easy"},
        headers={"Idempotency-Key": "77777777-7777-4777-8777-777777777777"},
    )
    assert refused.status_code == 422
    assert "easy" in refused.json()["title"].lower()


def test_an_unknown_difficulty_is_refused(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client = _client(tmp_path, monkeypatch)
    assert client.post("/v1/consent").status_code == 204
    refused = client.post(
        "/v1/sessions",
        json={"difficulty": "medium"},
        headers={"Idempotency-Key": "66666666-6666-4666-8666-666666666666"},
    )
    assert refused.status_code == 422


def test_a_pending_key_is_in_progress(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from datetime import UTC, datetime

    from app.core.idempotency import request_hash
    from app.core.ids import uuid7
    from app.db.models import Turn
    from app.db.session import get_engine
    from sqlalchemy.orm import Session

    client = _client(tmp_path, monkeypatch)
    assert client.post("/v1/consent").status_code == 204
    signed = sign_in(
        client,
        json={"device_id": "device-session", "display_name": "Explorer"},
    )
    user_id = signed.json()["user"]["id"]
    key = "33333333-3333-4333-8333-333333333333"
    with Session(get_engine()) as database:
        database.add(
            Turn(
                id=uuid7(),
                session_id=None,
                user_id=user_id,
                idempotency_key=key,
                kind="chat",
                status="pending",
                request_hash=request_hash({"theme": "food-culture"}),
                response_json=None,
                error_code=None,
                timings_ms=None,
                created_at=datetime.now(UTC),
                completed_at=None,
            )
        )
        database.commit()
    response = client.post(
        "/v1/sessions",
        json={"theme": "food-culture"},
        headers={"Idempotency-Key": key},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "IDEMPOTENCY_IN_PROGRESS"
    assert response.json()["retryable"] is True


def test_concurrent_starts_return_one_active_session(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from app.api import sessions

    client = _client(tmp_path, monkeypatch)
    assert client.post("/v1/consent").status_code == 204
    choose = sessions.pick_artifact
    both_read_active = Barrier(2)

    def choose_after_both_read(*args):  # type: ignore[no-untyped-def]
        both_read_active.wait(timeout=10)
        return choose(*args)

    monkeypatch.setattr(sessions, "pick_artifact", choose_after_both_read)

    def start(key: str):
        return client.post("/v1/sessions", json={}, headers={"Idempotency-Key": key})

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = sorted(
            pool.map(start, ["first-start", "second-start"]), key=lambda r: r.status_code
        )
    created, rejected = responses
    assert [r.status_code for r in responses] == [201, 409]
    assert rejected.json()["code"] == "SESSION_ACTIVE"
    assert rejected.json()["session_id"] == created.json()["id"]


def test_manage_independent_learning_sessions(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client = _client(tmp_path, monkeypatch)
    assert client.post("/v1/consent").status_code == 204
    start = {"workflow": "learning_v1", "theme": "food-culture", "multiple_sessions": True}
    sessions = []
    for key in ["first-library", "second-library"]:
        response = client.post("/v1/sessions", json=start, headers={"Idempotency-Key": key})
        assert response.status_code == 201, response.text
        sessions.append(response.json()["id"])
    first, second = sessions
    assert [s["id"] for s in client.get("/v1/sessions").json()] == [second, first]
    url = f"/v1/sessions/{first}"
    assert client.patch(url, json={"title": "   "}).status_code == 422
    assert client.patch(url, json={"title": " My hypothesis "}).json()["title"] == "My hypothesis"
    assert client.get(url).json()["title"] == "My hypothesis"
    from tests.test_discovery import capture

    for n in range(3):
        response = client.post(
            url + "/messages",
            json={"text": "My first investigation", "action": "probe_answer"},
            headers={"Idempotency-Key": f"probe-library-{n}"},
        )
        assert response.status_code == 200, response.text
    item = capture(
        client, first, "first-library-photo", client.get(url).json()["version"], "shape"
    )["item"]["id"]
    assert [
        i["id"] for i in client.get("/v1/inventory", params={"session_id": first}).json()["items"]
    ] == [item]
    assert client.get("/v1/inventory", params={"session_id": second}).json()["items"] == []
    assert client.get(f"/v1/sessions/{second}").json()["learning"]["phase"] == "opening_probes"
    headers = {
        "Authorization": "Bearer "
        + sign_in(client, json={"device_id": "other-library", "display_name": "Other"}).json()[
            "token"
        ]
    }
    assert client.get("/v1/sessions", headers=headers).json() == []
    assert client.patch(url, headers=headers, json={"title": "Other"}).status_code == 404
    assert client.delete(url, headers=headers).status_code == 404
    assert client.delete(url).status_code == 204
    assert client.get(f"/v1/items/{item}").status_code in {403, 404}
    for suffix in ["", "/messages"]:
        assert client.get(url + suffix).status_code == 404
    assert client.get("/v1/inventory", params={"session_id": first}).status_code == 404
    assert (
        client.post(
            "/v1/sessions", json=start, headers={"Idempotency-Key": "first-library"}
        ).status_code
        == 404
    )
    assert [s["id"] for s in client.get("/v1/sessions").json()] == [second]
    assert client.get(f"/v1/sessions/{second}/messages").json()["messages"]
