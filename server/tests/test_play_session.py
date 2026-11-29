from app.db.models import Artifact
from app.db.models import Session as SessionRow
from app.db.session import get_engine
from app.main import app
from fastapi.testclient import TestClient
from scripts.play_session import play
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.auth_support import sign_in
from tests.test_capture import _ready


def test_a_three_round_session_finishes_with_a_reveal(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _ready(tmp_path, monkeypatch)
    with Session(get_engine()) as database:
        row = database.scalars(select(SessionRow)).one()
        artifact = database.get(Artifact, row.artifact_id)
        assert artifact is not None
        answer = artifact.name_en
        for other in database.scalars(select(Artifact)):
            if other.id != artifact.id:
                database.delete(other)
        database.commit()
    with TestClient(app) as client:
        token = sign_in(client, json={"device_id": "player", "display_name": "E"}).json()["token"]
        reveal = play(client, answer, token)
    assert reveal["artifact"]["name"] == answer
    assert reveal["rounds_used"] >= 1
