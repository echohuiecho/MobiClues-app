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
    client.headers.pop("Authorization")
    assert client.get(lookup.json()[0]["image_url"]).status_code == 401
    assert (
        client.post(
            "/v1/admin/corpus/images/search", json={"track": "history", "query": "image"}
        ).status_code
        == 401
    )
