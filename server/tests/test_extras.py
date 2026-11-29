from app.config import get_settings
from app.db.models import Event
from app.db.session import get_engine
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tests.test_capture import _ready


def test_the_quiz_is_off_unless_enabled(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client, session_id = _ready(tmp_path, monkeypatch)
    hidden = client.post(
        f"/v1/sessions/{session_id}/quiz",
        json={"phase": "before", "answers": [1, 2, 3]},
    )
    assert hidden.status_code == 404
    monkeypatch.setattr(get_settings(), "quiz_enabled", True)
    stored = client.post(
        f"/v1/sessions/{session_id}/quiz",
        json={"phase": "before", "answers": [1, 2, 3]},
    )
    assert stored.status_code == 204
    with Session(get_engine()) as database:
        count = database.scalar(
            select(func.count()).select_from(Event).where(Event.type == "quiz.before")
        )
    assert count == 1


def test_progress_is_off_and_metrics_are_dev_only(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client, session_id = _ready(tmp_path, monkeypatch)
    hidden = client.get(f"/v1/sessions/{session_id}/progress")
    assert hidden.status_code == 404
    page = client.get("/dev/metrics")
    assert page.status_code == 200
    assert "sessions" in page.text
    monkeypatch.setattr(get_settings(), "progress_stream", True)
    stream = client.get(f"/v1/sessions/{session_id}/progress")
    assert stream.status_code == 200
    assert stream.headers["content-type"].startswith("text/event-stream")
