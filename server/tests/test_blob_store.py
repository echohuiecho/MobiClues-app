"""Image storage: the local folder and the Supabase Storage backend behave the same."""

from __future__ import annotations

import io
import json
from pathlib import Path

import httpx
import pytest
from app.config import get_settings, reset_settings
from app.db.session import reset_engine
from app.storage import store as store_module
from app.storage.blobs import blob_key, get_blob, put_blob
from app.storage.store import LocalBlobStore, StorageError, SupabaseBlobStore, reset_blob_stores

from tests.auth_support import sign_in

SERVICE_KEY = "service-role-test-key"


class FakeStorage:
    """Just enough of the Supabase Storage REST API, with the same missing-object answers."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.requests: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.headers.get("authorization") != f"Bearer {SERVICE_KEY}":
            return httpx.Response(403, json={"error": "unauthorized"})
        if request.headers.get("apikey") != SERVICE_KEY:
            return httpx.Response(403, json={"error": "unauthorized"})
        path = request.url.path.removeprefix("/storage/v1/")
        for prefix in ("object/authenticated/", "object/"):
            if path.startswith(prefix):
                bucket, _, key = path.removeprefix(prefix).partition("/")
                break
        else:
            return httpx.Response(404)
        if bucket != "mobiclues-blobs":
            return httpx.Response(400, json={"statusCode": "404", "error": "Bucket not found"})
        missing = httpx.Response(400, json={"statusCode": "404", "error": "not_found"})
        if request.method == "POST":
            if key in self.objects and request.headers.get("x-upsert") != "true":
                return httpx.Response(400, json={"statusCode": "409", "error": "Duplicate"})
            self.objects[key] = request.content
            return httpx.Response(200, json={"Key": f"{bucket}/{key}"})
        if request.method == "GET":
            return (
                httpx.Response(200, content=self.objects[key]) if key in self.objects else missing
            )
        if request.method == "HEAD":
            return httpx.Response(200) if key in self.objects else httpx.Response(400)
        if request.method == "DELETE":
            self.objects.pop(key, None)
            return httpx.Response(200, json=[])
        return httpx.Response(405)


def _supabase(fake: FakeStorage) -> SupabaseBlobStore:
    return SupabaseBlobStore(
        "https://project.supabase.co",
        SERVICE_KEY,
        "mobiclues-blobs",
        transport=httpx.MockTransport(fake.handler),
    )


@pytest.mark.parametrize("backend", ["local", "supabase"])
def test_both_backends_store_read_and_delete(backend: str, tmp_path: Path) -> None:
    fake = FakeStorage()
    store = LocalBlobStore(tmp_path) if backend == "local" else _supabase(fake)
    sha = put_blob(store, b"jpeg-bytes")
    assert put_blob(store, b"jpeg-bytes") == sha
    assert get_blob(store, sha) == b"jpeg-bytes"
    assert store.exists(blob_key(sha))
    assert store.get("artifacts/missing.jpg") is None
    assert not store.exists("artifacts/missing.jpg")
    store.put("artifacts/tin.jpg", b"one")
    store.put("artifacts/tin.jpg", b"two")
    assert store.get("artifacts/tin.jpg") == b"two"
    store.delete("artifacts/tin.jpg")
    store.delete("artifacts/tin.jpg")
    assert store.get("artifacts/tin.jpg") is None


def test_supabase_uploads_once_per_photo() -> None:
    fake = FakeStorage()
    store = _supabase(fake)
    put_blob(store, b"same")
    put_blob(store, b"same")
    assert [r.method for r in fake.requests].count("POST") == 1


def test_keys_cannot_escape_the_bucket(tmp_path: Path) -> None:
    for store in (LocalBlobStore(tmp_path), _supabase(FakeStorage())):
        for bad in ("../secret.jpg", "/abs.jpg", "a//b.jpg", ""):
            with pytest.raises(ValueError):
                store.get(bad)


def test_storage_errors_never_carry_the_key() -> None:
    def broken(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text=f"echo {request.headers['authorization']}")

    def offline(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route", request=request)

    for handler in (broken, offline):
        store = SupabaseBlobStore(
            "https://project.supabase.co",
            SERVICE_KEY,
            "mobiclues-blobs",
            transport=httpx.MockTransport(handler),
        )
        with pytest.raises(StorageError) as raised:
            store.put("artifacts/x.jpg", b"x")
        assert SERVICE_KEY not in str(raised.value)


@pytest.mark.sqlite_only
def test_settings_pick_supabase_when_both_values_are_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MOBICLUES_BLOB_STORE", "")
    monkeypatch.setenv("SUPABASE_URL", "https://project.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", SERVICE_KEY)
    reset_settings()
    assert get_settings().blob_store == "supabase"
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "")
    reset_settings()
    assert get_settings().blob_store == "local"
    monkeypatch.setenv("MOBICLUES_BLOB_STORE", "supabase")
    reset_settings()
    with pytest.raises(RuntimeError):
        get_settings()


def test_providers_can_be_set_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MOBICLUES_PROVIDERS", "openai")
    monkeypatch.setenv("MOBICLUES_PROVIDER_IMAGE", "mock")
    reset_settings()
    providers = get_settings().providers
    assert providers["image"] == "mock"
    assert {role: name for role, name in providers.items() if role != "image"} == dict.fromkeys(
        [role for role in providers if role != "image"], "openai"
    )


def _jpeg() -> bytes:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (32, 32), (210, 180, 140)).save(buffer, format="JPEG")
    return buffer.getvalue()


def test_a_hosted_capture_keeps_its_photo_in_supabase(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.main import app as api
    from fastapi.testclient import TestClient
    from scripts.seed import seed

    fake = FakeStorage()
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'hosted.db'}")
    monkeypatch.setenv("MOBICLUES_BLOB_DIR", str(tmp_path / "blobs"))
    monkeypatch.setenv("MOBICLUES_BLOB_STORE", "supabase")
    monkeypatch.setenv("SUPABASE_URL", "https://project.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", SERVICE_KEY)
    monkeypatch.setattr(store_module, "make_store", lambda settings: _supabase(fake))
    reset_settings()
    reset_engine()
    reset_blob_stores()
    seed()

    client = TestClient(api)
    signed = sign_in(client, json={"device_id": "device-x", "display_name": "E"})
    client.headers["Authorization"] = f"Bearer {signed.json()['token']}"
    assert client.post("/v1/consent").status_code == 204
    started = client.post(
        "/v1/sessions",
        json={"theme": "food-culture"},
        headers={"Idempotency-Key": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"},
    )
    assert started.status_code == 201, started.text
    meta = {
        "exif_stripped": True,
        "faces_checked": False,
        "faces_found": 0,
        "pii_checked": False,
        "client_version": "1.0.0",
        "sanitize_ms": 1,
    }
    turn = client.post(
        f"/v1/sessions/{started.json()['id']}/turns/capture",
        files={"image": ("mug.jpg", _jpeg(), "image/jpeg")},
        data={"meta": json.dumps(meta)},
        headers={"Idempotency-Key": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", "If-Match": '"1"'},
    )
    assert turn.status_code == 200, turn.text
    item = turn.json()["item"]

    assert len(fake.objects) == 1
    assert not (tmp_path / "blobs").exists()
    picture = client.get(item["image_url"])
    assert picture.status_code == 200
    assert picture.content == next(iter(fake.objects.values()))

    # Artifact pictures come only from Storage; none ship with the server.
    assert client.get("/v1/artifacts/tiffin-carrier/image").status_code == 404
    fake.objects["artifacts/tiffin-carrier.jpg"] = b"\xff\xd8stored"
    artifact = client.get("/v1/artifacts/tiffin-carrier/image")
    assert artifact.status_code == 200
    assert artifact.content == b"\xff\xd8stored"
