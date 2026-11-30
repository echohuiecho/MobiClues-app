from pathlib import Path

import pytest
from app.db.models import AgentDecision, AICall, Assessment, Event, LearningAction
from app.db.session import get_engine
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.test_discovery import capture, headers
from tests.test_sessions import _client


def test_three_round_tutoring_memory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(tmp_path, monkeypatch)
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "chat_per_minute", 100)
    assert client.post("/v1/consent").status_code == 204
    start = client.post(
        "/v1/sessions",
        json={"workflow": "learning_v1", "theme": "food-culture"},
        headers=headers("enroll", 1),
    )
    assert start.status_code == 201, start.text
    game = start.json()["id"]
    root = f"/v1/sessions/{game}"

    def session():
        return client.get(root).json()

    def chat(key, action, **fields):
        body = {"text": "I think the way it is used matters.", "action": action, **fields}
        return client.post(
            root + "/messages", json=body, headers=headers(key, session()["version"])
        )

    assert start.json()["max_rounds"] == 3
    assert session()["learning"]["phase"] == "opening_probes"
    assert client.get(root + "/messages").json()["messages"][0]["entry_type"] == "probe"
    assert chat("first", "probe_answer").json()["messages"][-1]["entry_type"] == "probe"
    diagnosis = chat("second", "probe_answer")
    assert diagnosis.status_code == 200, diagnosis.text
    assert chat("second", "probe_answer").json() == diagnosis.json()
    assert session()["learning"]["phase"] == "discovery"
    for n in range(3):
        assert chat(f"question{n}", "question").status_code == 200
    assert chat("over", "question").status_code == 409
    a = capture(client, game, "photo-a", session()["version"], "It holds something.")["item"]["id"]
    b = capture(client, game, "photo-b", session()["version"], "I could combine these.")["item"][
        "id"
    ]
    assert chat("old", "debrief", item_id=a).status_code == 409
    assert chat("early", "close_round").status_code == 409
    debrief = chat("debrief1", "debrief", peers=True, reflection=True)
    assert debrief.status_code == 200, debrief.text
    messages = debrief.json()["messages"]
    assert [m["peer_number"] for m in messages if m["entry_type"] == "simulated_peer"] == [1, 2]
    assert messages[-1]["entry_type"] == "reflection" and session()["learning"]["can_close"]
    assert chat("close1", "close_round").status_code == 200
    assert session()["round_no"] == 2 and session()["learning"]["questions"] == 0
    fusion = client.post(
        root + "/turns/fusion",
        json={"item_a_id": a, "item_b_id": b},
        headers=headers("fuse", session()["version"]),
    )
    assert fusion.status_code == 200, fusion.text
    assert chat("debrief2", "debrief").status_code == 200
    assert chat("close2", "close_round").status_code == 200
    capture(client, game, "photo-c", session()["version"], "Try another material.")
    assert chat("debrief3", "debrief").status_code == 200
    assert chat("close3", "close_round").status_code == 200
    assert session()["learning"]["phase"] == "final_submission"
    final = client.post(
        root + "/final-submission",
        json={"item_id": b},
        headers=headers("submit", session()["version"]),
    )
    assert final.status_code == 200, final.text
    assert final.json()["reflection_prompt"]
    with Session(get_engine()) as db:
        assert len(db.scalars(select(Assessment)).all()) == 4
        decisions = db.scalars(select(AgentDecision)).all()
        assert all(
            db.get_one(AICall, d.ai_call_id).turn_id == d.turn_id for d in decisions if d.ai_call_id
        )
        gates = {d.output["route"] for d in decisions if d.node == "gate"}
        assert gates == {"skip", "fresh", "reuse"}
        events = db.scalars(
            select(Event.sequence_no).where(Event.session_id == game).order_by(Event.sequence_no)
        ).all()
        assert events == list(range(1, len(events) + 1))
        actions = db.scalars(
            select(LearningAction.action).where(LearningAction.session_id == game)
        ).all()
        assert actions.count("probe_answer") == 2 and actions.count("close_round") == 3


def test_failed_agent_attempt_is_audited_and_retry_commits_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.agents.tutoring import PROMPTS
    from app.db.models import Turn
    from app.providers.mock import MockLLM

    client = _client(tmp_path, monkeypatch)
    client.post("/v1/consent")
    started = client.post(
        "/v1/sessions", json={"workflow": "learning_v1"}, headers=headers("enroll", 1)
    )
    root = "/v1/sessions/" + started.json()["id"]
    client.post(root + "/messages", json={"text": "One idea"}, headers=headers("first", 1))
    original = MockLLM._value
    fail_once = True

    def failing(provider, schema, system, parts, digest):
        nonlocal fail_once
        if system == PROMPTS["scaffold"] and fail_once:
            fail_once = False
            raise RuntimeError("mock provider unavailable")
        return original(provider, schema, system, parts, digest)

    monkeypatch.setattr(MockLLM, "_value", failing)
    body = {"text": "I would compare materials.", "session_version": 2}
    response = client.post(root + "/messages", json=body, headers=headers("second", 2))
    assert response.status_code == 502
    assert client.get(root).json()["version"] == 2
    with Session(get_engine()) as db:
        turn = db.scalars(select(Turn).where(Turn.idempotency_key == "second")).one()
        assert turn.status == "failed" and db.get(Assessment, turn.id) is None
        assert {
            call.outcome for call in db.scalars(select(AICall).where(AICall.turn_id == turn.id))
        } == {"ok", "schema_error"}
    accepted = client.post(root + "/messages", json=body, headers=headers("second", 2))
    assert accepted.status_code == 200, accepted.text
    replay = client.post(root + "/messages", json=body, headers=headers("second", 2))
    assert replay.json() == accepted.json() and client.get(root).json()["version"] == 3
