import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from app.agents.discovery import aggregate, scoring_prompt
from app.agents.discovery_schemas import Facets, Relevance
from app.config import get_settings
from app.db.models import AICall, Discovery, FinalSubmission, ItemScore, Participant, SessionRound
from app.db.models import Session as Game
from app.db.session import get_engine
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tests.test_capture import _jpeg, _ready


def test_scorer_receives_the_private_reference_and_calibration() -> None:
    prompt = scoring_prompt(
        {
            "title": "Target A",
            "reference": "Reference B",
            "profile": {"conceptual": "Practice C", "visual": "Shape D", "cultural": "Context E"},
            "anchors": ["Example F"],
        }
    )
    for value in ("Target A", "Reference B", "Practice C", "Shape D", "Context E", "Example F"):
        assert value in prompt
    assert "{{" not in prompt
    assert "user JSON" in prompt


def test_missing_reference_cannot_be_scored_as_zero() -> None:
    with pytest.raises(ValueError, match="scoring reference"):
        scoring_prompt({"title": "Target", "reference": "Example", "profile": {}})


def headers(key: str, version: int) -> dict[str, str]:
    return {"Idempotency-Key": key, "If-Match": str(version)}


def capture(client: TestClient, game: str, key: str, version: int, note: str) -> dict:
    r, g, b = hashlib.sha256(key.encode()).digest()[:3]
    response = client.post(
        f"/v1/sessions/{game}/turns/capture",
        files={"image": ("object.jpg", _jpeg((r, g, b)), "image/jpeg")},
        data={"meta": json.dumps({"learner_note": note})},
        headers=headers(key, version),
    )
    assert response.status_code == 200, response.text
    return response.json()


def assessed_round(legacy: str, photos: int = 0) -> tuple[str, str]:
    with Session(get_engine()) as db:
        old = db.get_one(Game, legacy)
        owner, artifact = old.user_id, old.artifact_id
        old.status = "ended"
        db.add(Participant(user_id=owner))
        db.flush()
        game = Game(
            id="learning",
            user_id=owner,
            artifact_id=artifact,
            workflow_version="learning_v1",
            status="active",
            round_no=1,
            max_rounds=3,
            clue_level=1,
            version=1,
            started_at=datetime.now(UTC),
        )
        db.add(game)
        db.flush()
        db.add(
            SessionRound(
                session_id="learning",
                user_id=owner,
                round_no=1,
                photos=photos,
                phase="discovery",
                level="NO_KNOWLEDGE",
            )
        )
        db.commit()
    return owner, artifact


def test_learning_discovery_and_final_selection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, legacy = _ready(tmp_path, monkeypatch)
    old_item = capture(client, legacy, "old-photo", 1, "")["item"]["id"]
    owner, artifact = assessed_round(legacy)
    root = "/v1/sessions/learning"
    assert client.get("/v1/inventory").json()["items"] == []
    rejected = client.post(
        root + "/turns/capture",
        files={"image": ("bad.jpg", b"invalid", "image/jpeg")},
        data={"meta": "{}"},
        headers=headers("bad-image", 1),
    )
    assert rejected.status_code == 415 and rejected.json()["code"] == "UNSUPPORTED_MEDIA"
    assert client.get(root).json()["version"] == 1
    first = capture(client, "learning", "one", 1, "I see a pattern.")
    assert capture(client, "learning", "one", 1, "I see a pattern.") == first
    r, g, b = hashlib.sha256(b"one").digest()[:3]
    duplicate = client.post(
        root + "/turns/capture",
        files={"image": ("again.jpg", _jpeg((r, g, b)), "image/jpeg")},
        data={"meta": "{}"},
        headers=headers("duplicate", 2),
    )
    assert duplicate.status_code == 409
    assert client.get(root).json()["learning"]["photos"] == 1
    second = capture(client, "learning", "two", 2, "Compare these marks.")
    assert first["item"]["score"]["aggregate"] == 5.8
    assert first["item"]["discovery"]["learner_note"] == "I see a pattern."
    assert second["session"]["round_no"] == 1 and second["session"]["status"] == "active"
    assert second["item"]["score"]["tier"] == "SR"
    assert "same relevance" in second["clue"]["text"]
    assert client.get(root).json()["current_clue"] == second["clue"]
    assert client.post(root + "/end", headers=headers("end", 3)).status_code == 409
    assert (
        client.post(
            root + "/final-submission",
            json={"item_id": first["item"]["id"]},
            headers=headers("early", 3),
        ).status_code
        == 409
    )
    assert (
        client.post(
            root + "/messages",
            json={"text": "Discuss it", "item_id": old_item},
            headers=headers("other-chat", 3),
        ).status_code
        == 403
    )
    a, b = first["item"]["id"], second["item"]["id"]
    assert (
        client.post(
            root + "/turns/fusion",
            json={"item_a_id": a, "item_b_id": old_item},
            headers=headers("other-fusion", 3),
        ).status_code
        == 403
    )
    body = {"item_a_id": a, "item_b_id": b, "learner_note": "Put counters in rows."}
    fused = client.post(root + "/turns/fusion", json=body, headers=headers("combine", 3))
    assert fused.status_code == 200, fused.text
    item = fused.json()["item"]
    assert item["parents"] == [a, b] and item["discovery"]["lineage"]["from_b"]
    assert client.get(item["image_url"]).content.startswith(b"\xff\xd8")
    detail = client.get("/v1/items/" + item["id"]).json()
    assert detail["discovery"]["clue"] == fused.json()["clue"]["text"]
    assert (
        client.post(root + "/turns/fusion", json=body, headers=headers("extra", 4)).status_code
        == 409
    )
    from app.agents.tutoring import PROMPTS
    from app.providers.base import ImagePart, TextPart
    from app.providers.mock import MockLLM

    original_value = MockLLM._value
    seen = []

    def record_input(provider, schema, system, parts, digest):
        if PROMPTS["answer"] in system:
            seen.extend(parts)
        return original_value(provider, schema, system, parts, digest)

    monkeypatch.setattr(MockLLM, "_value", record_input)
    assert (
        client.post(
            root + "/messages",
            json={"text": "What did these parents contribute?", "item_id": item["id"]},
            headers=headers("about", 4),
        ).status_code
        == 200
    )
    from xml.etree import ElementTree

    attached = next(part.text for part in seen if isinstance(part, TextPart))
    evidence = json.loads(
        ElementTree.fromstring("<root>" + attached + "</root>").findtext("item") or "{}"
    )
    assert evidence["discovery"] == detail["discovery"] and evidence["parents"] == [a, b]
    assert any(
        isinstance(part, ImagePart) and part.data == client.get(item["image_url"]).content
        for part in seen
    )
    with Session(get_engine()) as db:
        assert db.scalar(select(func.count()).select_from(Discovery)) == 3
        row = db.get_one(SessionRound, ("learning", 1))
        assert (row.photos, row.fusions, row.turn_sequence) == (2, 1, 4)
        discovery = db.get_one(Discovery, item["id"])
        score = db.get_one(ItemScore, discovery.score_id)
        assert "profile" in score.evidence and len(discovery.profile_version) == 64
        assert discovery.policy_version == get_settings().learning_scoring.version
        assert len(list(db.scalars(select(AICall).where(AICall.turn_id == discovery.turn_id)))) == 3
        # Milestone 010 owns round closure. Begin at its persisted handoff for this assertion.
        game = db.get_one(Game, "learning")
        game.round_no = 3
        game.version += 1
        db.add(
            SessionRound(
                session_id=game.id,
                user_id=owner,
                round_no=3,
                phase="final_submission",
                level="SOME_KNOWLEDGE",
            )
        )
        db.commit()
    assert (
        client.post(
            root + "/final-submission",
            json={"item_id": old_item},
            headers=headers("wrong-final", 6),
        ).status_code
        == 403
    )
    for _ in range(2):
        reveal = client.post(
            root + "/final-submission", json={"item_id": item["id"]}, headers=headers("final", 6)
        )
        assert reveal.status_code == 200, reveal.text
        assert reveal.json()["submitted_item_id"] == item["id"]
        assert reveal.json()["rounds_used"] == 3 and reveal.json()["reflection_prompt"]
    assert client.post(root + "/end", headers=headers("reveal", 7)).json() == reveal.json()
    from app.core.teaching_annotations import teaching_annotations

    with Session(get_engine()) as db:
        tags = teaching_annotations(db, "learning")
        assert tags[first["messages"][0]["id"]][0].role == "Item creation"
        fusion_tag = tags[fused.json()["messages"][0]["id"]][0]
        assert (fusion_tag.role, fusion_tag.label) == ("Item fusion", item["score"]["tier"])
        assert any(
            tag.label == "Attached item discussed" for group in tags.values() for tag in group
        )
        assert any(tag.label == "Closing reflection" for group in tags.values() for tag in group)
    with Session(get_engine()) as db:
        assert db.get_one(FinalSubmission, "learning").item_id == item["id"]
        assert db.get_one(SessionRound, ("learning", 3)).phase == "revealed"
        db.add(
            Game(
                id="next",
                user_id=owner,
                artifact_id=artifact,
                workflow_version="learning_v1",
                status="active",
                round_no=1,
                max_rounds=3,
                clue_level=1,
                version=1,
                started_at=datetime.now(UTC),
            )
        )
        db.flush()
        db.add(
            SessionRound(
                session_id="next",
                user_id=owner,
                round_no=1,
                phase="discovery",
                level="SOME_KNOWLEDGE",
            )
        )
        db.commit()
    assert client.get("/v1/inventory").json()["items"] == []
    assert (
        client.post(
            "/v1/sessions/next/messages",
            json={"text": "Look", "item_id": item["id"]},
            headers=headers("next-chat", 1),
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/v1/sessions/next/turns/fusion", json=body, headers=headers("combine", 1)
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/v1/sessions/next/turns/fusion", json=body, headers=headers("next-combine", 1)
        ).status_code
        == 403
    )


@pytest.mark.parametrize(
    ("value", "tier"), [(0, "N"), (3, "R"), (5, "SR"), (7, "SSR"), (9, "UR"), (10, "UR")]
)
def test_paper_tier_boundaries(value: int, tier: str) -> None:
    result = Relevance.model_construct(
        scores=Facets(conceptual=value, cultural=value, visual=value)
    )
    assert aggregate(result, get_settings().learning_scoring).tier == tier


def test_only_one_capture_claims_the_last_photo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio

    from app.core import discovery
    from app.db.models import Turn

    client, legacy = _ready(tmp_path, monkeypatch)
    assessed_round(legacy, photos=4)
    describe = discovery.create_photo

    async def interleave(settings, draft, image, note):
        if note == "Compare the rows":
            await asyncio.to_thread(capture, client, "learning", "winner", 1, "Count the rows")
        return await describe(settings, draft, image, note)

    monkeypatch.setattr(discovery, "create_photo", interleave)
    data = {"meta": json.dumps({"learner_note": "Compare the rows"})}
    for version in (1, 2):
        response = client.post(
            "/v1/sessions/learning/turns/capture",
            data=data,
            files={"image": ("object.jpg", _jpeg(), "image/jpeg")},
            headers=headers("racing", version),
        )
        assert response.status_code == 409, response.text
        if version == 1:
            assert response.json()["code"] == "VERSION_CONFLICT"
        else:
            assert "allowance" in response.json()["title"]
    assert capture(client, "learning", "winner", 1, "Count the rows")["session"]["version"] == 2
    with Session(get_engine()) as db:
        assert db.get_one(SessionRound, ("learning", 1)).photos == 5
        assert db.scalar(select(func.count()).select_from(Discovery)) == 1
        attempt = db.scalars(select(Turn).where(Turn.idempotency_key == "racing")).one()
        assert (
            db.scalar(select(func.count()).select_from(AICall).where(AICall.turn_id == attempt.id))
            == 2
        )
