import io
import json

from app.config import reset_settings
from app.db.models import Clue, Event, InventorySnapshot, Item, ItemScore, Message
from app.db.session import get_engine, reset_engine
from app.main import app
from fastapi.testclient import TestClient
from PIL import Image
from scripts.seed import seed
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tests.auth_support import sign_in

TABLES = (Item, ItemScore, Message, Clue, Event, InventorySnapshot)


def _jpeg() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (24, 24), (180, 140, 90)).save(buffer, format="JPEG")
    return buffer.getvalue()


def _counts() -> dict[str, int]:
    found: dict[str, int] = {}
    with Session(get_engine()) as database:
        for model in TABLES:
            total = database.scalar(select(func.count()).select_from(model))
            found[model.__tablename__] = int(total or 0)
    return found


def _client(tmp_path, monkeypatch) -> tuple[TestClient, str]:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'fault.db'}")
    monkeypatch.setenv("MOBICLUES_BLOB_DIR", str(tmp_path / "blobs"))
    reset_settings()
    reset_engine()
    seed()
    client = TestClient(app)
    signed = sign_in(
        client,
        json={"device_id": "device-fault", "display_name": "Explorer"},
    )
    client.headers["Authorization"] = f"Bearer {signed.json()['token']}"
    assert client.post("/v1/consent").status_code == 204
    started = client.post(
        "/v1/sessions",
        json={"theme": "food-culture"},
        headers={"Idempotency-Key": "cccccccc-cccc-4ccc-8ccc-cccccccccccc"},
    )
    return client, started.json()["id"]


def _capture(client: TestClient, session_id: str, key: str, match: str) -> object:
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


def test_each_fault_leaves_the_tables_unchanged(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client, session_id = _client(tmp_path, monkeypatch)
    version = 1
    for index, stage in enumerate(("after_score", "before_commit", "mid_commit")):
        before = _counts()
        assert client.post("/v1/dev/fault", json={"stage": stage}).status_code == 204
        key = f"dddddddd-dddd-4ddd-8ddd-ddddddddddd{index}"
        match = f'"{version}"'
        failed = _capture(client, session_id, key, match)
        assert failed.status_code == 500
        assert _counts() == before
        again = _capture(client, session_id, key, match)
        assert again.status_code == 200
        version = again.json()["session"]["version"]
        assert version == index + 2
