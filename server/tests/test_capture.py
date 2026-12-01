import io
import json

from app.config import reset_settings
from app.db.session import reset_engine
from app.main import app
from fastapi.testclient import TestClient
from PIL import Image
from scripts.seed import seed

from tests.auth_support import sign_in


def _jpeg(color: tuple[int, int, int] = (210, 180, 140)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (32, 32), color).save(buffer, format="JPEG")
    return buffer.getvalue()


def _ready(tmp_path, monkeypatch) -> tuple[TestClient, str]:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'capture.db'}")
    monkeypatch.setenv("MOBICLUES_BLOB_DIR", str(tmp_path / "blobs"))
    reset_settings()
    reset_engine()
    seed()
    client = TestClient(app)
    signed = sign_in(
        client,
        json={"device_id": "device-capture", "display_name": "Explorer"},
    )
    client.headers["Authorization"] = f"Bearer {signed.json()['token']}"
    assert client.post("/v1/consent").status_code == 204
    started = client.post(
        "/v1/sessions",
        json={"theme": "food-culture"},
        headers={"Idempotency-Key": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"},
    )
    assert started.status_code == 201
    return client, started.json()["id"]


def _post(client: TestClient, session_id: str, key: str, match: str = '"1"') -> object:
    meta = {
        "exif_stripped": True,
        "faces_checked": True,
        "faces_found": 0,
        "pii_checked": True,
        "client_version": "1.0.0",
        "sanitize_ms": 1,
    }
    return client.post(
        f"/v1/sessions/{session_id}/turns/capture",
        files={"image": ("mug.jpg", _jpeg(), "image/jpeg")},
        data={"meta": json.dumps(meta)},
        headers={"Idempotency-Key": key, "If-Match": match},
    )


def test_a_mug_photo_returns_a_turn(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client, session_id = _ready(tmp_path, monkeypatch)
    key = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
    response = _post(client, session_id, key)
    assert response.status_code == 200
    body = response.json()
    assert body["item"]["origin"] == "capture"
    assert body["item"]["score"]["tier"] in {"N", "R", "SR", "SSR", "UR"}
    assert body["session"]["version"] == 2
    assert body["session"]["round_no"] == 2
    assert "artifact_id" not in body["session"]
    replay = _post(client, session_id, key)
    assert replay.status_code == 200
    assert replay.headers["Idempotent-Replay"] == "true"
    assert replay.json()["turn_id"] == body["turn_id"]


def test_the_daily_cap_stops_a_capture(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from datetime import UTC, datetime

    from app.core.ids import uuid7
    from app.db.models import AICall
    from app.db.session import get_engine
    from sqlalchemy.orm import Session

    client, session_id = _ready(tmp_path, monkeypatch)
    with Session(get_engine()) as database:
        database.add(
            AICall(
                id=uuid7(),
                turn_id=None,
                agent="curator",
                provider="gemini",
                model_id="gemini-3.5-flash",
                prompt_version="v1",
                temperature=0.2,
                latency_ms=1,
                input_tokens=1,
                output_tokens=1,
                est_cost_usd=3.0,
                outcome="ok",
                created_at=datetime.now(UTC),
            )
        )
        database.commit()
    response = _post(client, session_id, "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee")
    assert response.status_code == 503
    assert response.json()["code"] == "BUDGET_EXCEEDED"


class _Face:
    def scores(self, image: object) -> list[float]:
        del image
        return [0.95]


def test_a_face_never_creates_a_model_call(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from app.db.models import AICall
    from app.db.session import get_engine
    from sqlalchemy import func, select
    from sqlalchemy.orm import Session

    client, session_id = _ready(tmp_path, monkeypatch)
    app.state.face_finder = _Face()
    try:
        response = _post(client, session_id, "ffffffff-ffff-4fff-8fff-ffffffffffff")
    finally:
        del app.state.face_finder
    assert response.status_code == 422
    assert response.json()["code"] == "FACE_DETECTED"
    with Session(get_engine()) as database:
        calls = database.scalar(select(func.count()).select_from(AICall))
    assert calls == 0


def test_the_last_round_ends_the_session(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from app.db.models import Session as SessionRow
    from app.db.session import get_engine
    from sqlalchemy.orm import Session

    client, session_id = _ready(tmp_path, monkeypatch)
    with Session(get_engine()) as database:
        row = database.get(SessionRow, session_id)
        assert row is not None
        row.max_rounds = 1
        database.commit()
    finished = _post(client, session_id, "99999999-9999-4999-8999-999999999999", '"1"')
    assert finished.status_code == 200
    assert finished.json()["session"]["status"] == "ended"
