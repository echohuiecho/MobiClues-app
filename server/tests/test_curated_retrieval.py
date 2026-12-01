from pathlib import Path

import numpy as np
import pytest
from app.config import get_settings
from app.core import curated
from app.db.models import AgentDecision, AICall, CorpusPublication, CorpusRevision, SessionCorpus
from app.db.session import get_engine
from app.providers import corpus_vectors as vectors
from qdrant_client import QdrantClient
from scripts.publish_history import main as publish_history
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tests.auth_support import sign_in
from tests.test_admin import _client
from tests.test_discovery import headers


class Encoder:
    def __init__(self, size: int):
        self.vector = np.ones(size, dtype=np.float32)

    def embed(self, values):
        return (self.vector for _ in values) if isinstance(values, list) else iter([self.vector])

    def query_embed(self, query):
        return iter([self.vector])


def test_history_publication_search_and_pins(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    client, _ = _client(tmp_path, monkeypatch, admin=True)
    monkeypatch.setattr(vectors, "connect", lambda _: QdrantClient(path=str(tmp_path / "index")))
    monkeypatch.setattr(
        vectors, "text_encoder", lambda name: Encoder(512 if "clip" in name else 384)
    )
    monkeypatch.setattr(vectors, "image_encoder", lambda _: Encoder(512))
    publish_history()
    publish_history()
    with Session(get_engine()) as db:
        assert db.scalar(select(func.count()).select_from(CorpusRevision)) == 3
        assert (
            db.scalar(select(func.count()).select_from(AICall).where(AICall.agent == "embedding"))
            == 6
        )
        rows = curated.published(db, "history")
        assert len(curated.readings(rows)) == 43
        ids = {r.id for r in rows}

    assert client.get("/v1/learning/tracks").json() == ["history"]
    lookup = client.post(
        "/v1/admin/corpus/images/search", json={"track": "history", "query": "ivory figures"}
    )
    assert lookup.status_code == 200, lookup.text
    assert len(lookup.json()) == 3
    assert client.get(lookup.json()[0]["image_url"]).headers["content-type"] == "image/jpeg"
    assert client.post("/v1/consent").status_code == 204
    started = client.post(
        "/v1/sessions",
        json={"theme": "history", "workflow": "learning_v1"},
        headers=headers("history-opening", 1),
    )
    assert started.status_code == 201, started.text
    sid = started.json()["id"]
    with Session(get_engine()) as db:
        pin = db.get_one(SessionCorpus, sid)
        assert set(pin.track_revisions) == ids
        old = db.get_one(CorpusRevision, pin.target_revision)
        aid, revision = old.artifact_id, old.id
        old_passages = curated.readings([old])
    route = f"/v1/admin/artifacts/{aid}"
    patch = {"reading_text": "A replacement passage used for an educator indexing test."}
    assert client.patch(route, json=patch).status_code == 200

    def offline(_):
        raise OSError("unavailable")

    with monkeypatch.context() as limited:
        limited.setattr(vectors, "connect", offline)
        assert client.post(route + "/publish").status_code == 503
    with Session(get_engine()) as db:
        assert db.get_one(CorpusPublication, aid).revision_id == revision
    updated = client.post(route + "/publish")
    assert updated.status_code == 200, updated.text
    assert updated.json()["indexed_revision"] != revision
    with Session(get_engine()) as db:
        pin = db.get_one(SessionCorpus, sid)
        assert pin.target_revision == revision
        row = db.get_one(CorpusRevision, revision)
        find = curated.retriever(get_settings(), [row])
        db.rollback()
        calls = []
        retrieved = find("history", calls, None)
        assert retrieved and set(retrieved) <= set(old_passages)
        assert calls and calls[0].outcome == "ok"
    for i, action in enumerate(
        ["probe_answer", "probe_answer", "probe_answer", "question", "question"]
    ):
        reply = client.post(
            f"/v1/sessions/{sid}/messages",
            json={"text": "How were these objects used?", "action": action},
            headers=headers(f"pin-{i}", i + 1),
        )
        assert reply.status_code == 200, reply.text
    with Session(get_engine()) as db:
        calls = list(db.scalars(select(AgentDecision).where(AgentDecision.node == "retrieve")))
        assert len(calls) == 1 and calls[0].output["store"] == "qdrant"
        allowed = curated.readings(
            list(db.scalars(select(CorpusRevision).where(CorpusRevision.id.in_(ids))))
        )
        assert calls[0].evidence_ids and set(calls[0].evidence_ids) <= set(allowed)
    annotations = f"/v1/admin/sessions/{sid}/teaching-annotations"
    tags = client.get(annotations)
    assert tags.status_code == 200, tags.text
    by_message = tags.json()
    flat = [tag for group in by_message.values() for tag in group]
    assert [tag["values"] for tag in flat if tag["label"] == "{{0}} {{1}} of {{2}}"] == [
        ["Recall probe", 1, 3],
        ["Conceptual probe", 2, 3],
        ["Applied probe", 3, 3],
    ]
    assert {tag["label"] for tag in flat if tag["role"] == "Gating Agent"} == {
        "Retrieval skipped",
        "Fresh retrieval",
        "Earlier evidence reused",
    }
    assert any(
        [tag["role"] for tag in group]
        == ["Scaffolding Agent", "Gating Agent", "Query Refiner", "Retriever", "Answer Generator"]
        for group in by_message.values()
    )
    assert all(value not in tags.text for value in [aid, revision, "rationale", "expected_points"])
    admin_path = "/v1/admin/learning-tracks"
    assignment = admin_path + "/history/assignment"
    settings = client.get(admin_path).json()
    assert len(settings) == 1 and settings[0]["fixed_artifact_id"] is None
    targets = {entry["artifact_id"]: entry["name"] for entry in settings[0]["targets"]}
    assert set(targets.values()) == {
        "Lewis Chessmen",
        "Olduvai Stone Chopping Tool",
        "Rhind Mathematical Papyrus",
    }
    assert client.put(assignment, json={"fixed_artifact_id": "unpublished"}).status_code == 422
    assert (
        client.put(admin_path + "/missing/assignment", json={"fixed_artifact_id": aid}).status_code
        == 404
    )
    signed = sign_in(client, json={"device_id": "track-learner", "display_name": "Learner"})
    learner = {"Authorization": f"Bearer {signed.json()['token']}"}
    assert client.get(annotations, headers=learner).status_code == 403
    assert client.get(admin_path, headers=learner).status_code == 403
    assert (
        client.put(assignment, headers=learner, json={"fixed_artifact_id": aid}).status_code == 403
    )
    assert client.post("/v1/consent", headers=learner).status_code == 204

    def start(key):
        response = client.post(
            "/v1/sessions",
            headers={**learner, **headers(key, 1)},
            json={"theme": "history", "workflow": "learning_v1", "multiple_sessions": True},
        )
        assert response.status_code == 201, response.text
        assert all(name not in response.text for name in targets.values())
        with Session(get_engine()) as db:
            pinned = db.get_one(SessionCorpus, response.json()["id"])
            assert len(pinned.track_revisions) == len(targets)
            return response.json()["id"], db.get_one(
                CorpusRevision, pinned.target_revision
            ).artifact_id

    assert client.put(assignment, json={"fixed_artifact_id": aid}).status_code == 204
    assert client.get(admin_path).json()[0]["fixed_artifact_id"] == aid
    fixed_session, first = start("fixed-target")
    assert client.get(f"/v1/admin/sessions/{fixed_session}/teaching-annotations").status_code == 404
    assert first == aid
    assert client.put(assignment, json={"fixed_artifact_id": None}).status_code == 204
    second_session, second = start("automatic-1")
    assert second != first
    assert client.delete(f"/v1/sessions/{second_session}", headers=learner).status_code == 204
    _, third = start("automatic-2")
    assert {first, second, third} == set(targets)
    with Session(get_engine()) as db:
        pinned = db.get_one(SessionCorpus, fixed_session)
        assert db.get_one(CorpusRevision, pinned.target_revision).artifact_id == aid
    client.headers.pop("Authorization")
    assert client.get(lookup.json()[0]["image_url"]).status_code == 401
    assert (
        client.post(
            "/v1/admin/corpus/images/search", json={"track": "history", "query": "image"}
        ).status_code
        == 401
    )
