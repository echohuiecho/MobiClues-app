from datetime import UTC, datetime

from app.agents.schemas import TutorReply
from app.api import messages as messages_api
from app.config import reset_settings
from app.core.ids import uuid7
from app.db.models import AICall, Item
from app.db.session import get_engine, reset_engine
from app.main import app
from app.providers.base import LLMResult, TextPart
from fastapi.testclient import TestClient
from pydantic import BaseModel
from scripts.seed import seed
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.auth_support import sign_in
from tests.test_capture import _ready


class RecordingTutor:
    def __init__(self) -> None:
        self.parts: list[TextPart | object] = []

    async def generate_json(
        self,
        *,
        system: str,
        parts: list[TextPart],
        schema: type[BaseModel],
        temperature: float,
        seed: int | None,
        timeout_s: float,
    ) -> LLMResult[BaseModel]:
        del system, schema, temperature, seed, timeout_s
        self.parts = list(parts)
        return LLMResult(
            value=TutorReply(
                text="Look at how it is used, not only what it is made from.",
                level=1,
                dimension="conceptual",
                question=None,
            ),
            model_id="stand-in",
            latency_ms=1,
            input_tokens=3,
            output_tokens=4,
            est_cost_usd=0.0,
        )


def _use_stand_in(monkeypatch) -> RecordingTutor:  # type: ignore[no-untyped-def]
    tutor = RecordingTutor()
    monkeypatch.setattr(messages_api, "llm_for", lambda _settings, _role: tutor)
    return tutor


def test_chat_does_not_spend_a_round(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _use_stand_in(monkeypatch)
    client, session_id = _ready(tmp_path, monkeypatch)
    before = client.get(f"/v1/sessions/{session_id}").json()
    sent = client.post(
        f"/v1/sessions/{session_id}/messages",
        json={"text": "Could it be something you carry?"},
        headers={"Idempotency-Key": "66666666-6666-4666-8666-666666666666"},
    )
    assert sent.status_code == 200, sent.text
    messages = sent.json()["messages"]
    assert [message["role"] for message in messages] == ["user", "agent"]
    assert messages[1]["agent"] == "tutor"
    assert all(message["agent"] != "merchant" for message in messages)
    after = client.get(f"/v1/sessions/{session_id}").json()
    assert after["version"] == before["version"]
    assert after["round_no"] == before["round_no"]
    history = client.get(f"/v1/sessions/{session_id}/messages")
    assert history.status_code == 200
    assert all(message["agent"] != "merchant" for message in history.json()["messages"])
    user_message = next(
        message for message in history.json()["messages"] if message["role"] == "user"
    )
    rest = client.get(
        f"/v1/sessions/{session_id}/messages",
        params={"after": user_message["id"], "limit": 1},
    )
    assert rest.status_code == 200
    assert rest.json()["messages"]
    with Session(get_engine()) as database:
        call = database.scalar(select(AICall).where(AICall.agent == "tutor"))
    assert call is not None
    assert call.model_id == "stand-in"


def test_a_later_turn_includes_the_earlier_player_line(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    tutor = _use_stand_in(monkeypatch)
    client, session_id = _ready(tmp_path, monkeypatch)
    first = "Could it be something you carry?"
    client.post(
        f"/v1/sessions/{session_id}/messages",
        json={"text": first},
        headers={"Idempotency-Key": "66666666-6666-4666-8666-666666666666"},
    )
    second = client.post(
        f"/v1/sessions/{session_id}/messages",
        json={"text": "What else should I look for?"},
        headers={"Idempotency-Key": "77777777-7777-4777-8777-777777777777"},
    )
    assert second.status_code == 200, second.text
    sent = "\n".join(part.text for part in tutor.parts if isinstance(part, TextPart))
    assert f"Player: {first}" in sent
    assert "Player: What else should I look for?" in sent


def test_an_inventory_item_can_be_discussed_without_an_expedition(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    tutor = _use_stand_in(monkeypatch)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'desk.db'}")
    monkeypatch.setenv("MOBICLUES_BLOB_DIR", str(tmp_path / "blobs"))
    reset_settings()
    reset_engine()
    seed()
    client = TestClient(app)
    signed = sign_in(
        client,
        json={"device_id": "device-desk", "display_name": "Explorer"},
    )
    client.headers["Authorization"] = f"Bearer {signed.json()['token']}"
    assert client.post("/v1/consent").status_code == 204
    item_id = uuid7()
    with Session(get_engine()) as database:
        database.add(
            Item(
                id=item_id,
                owner_id=signed.json()["user"]["id"],
                origin="capture",
                title="Wooden mooncake mould",
                description="A carved wooden mould for mooncakes.",
                markings=[],
                materials=["camphor wood"],
                visual_features=["round carved face"],
                image_sha256=None,
                parent_a_id=None,
                parent_b_id=None,
                created_turn_id=None,
                created_at=datetime.now(UTC),
            )
        )
        database.commit()
    sent = client.post(
        "/v1/messages",
        json={"text": "What is this used for?", "item_id": item_id},
        headers={"Idempotency-Key": "88888888-8888-4888-8888-888888888888"},
    )
    assert sent.status_code == 200, sent.text
    asked = "\n".join(part.text for part in tutor.parts if isinstance(part, TextPart))
    assert "Wooden mooncake mould" in asked
    assert "camphor wood" in asked
    assert "What is this used for?" in asked
    history = client.get("/v1/messages")
    assert history.status_code == 200
    user_message = next(
        message for message in history.json()["messages"] if message["role"] == "user"
    )
    assert user_message["attachment"]["item_id"] == item_id
    missing = client.post(
        "/v1/messages",
        json={"text": "And this?", "item_id": "missing-item"},
        headers={"Idempotency-Key": "99999999-9999-4999-8999-999999999999"},
    )
    assert missing.status_code == 404
