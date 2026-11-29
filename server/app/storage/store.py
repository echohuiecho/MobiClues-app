"""Where image bytes live: a local folder in development, a private Supabase bucket when hosted.

Keys are relative paths such as `ab/cd/<sha256>.jpg` or `artifacts/<id>.jpg`. Callers never see
which backend is in use. The service-role key is sent only to Supabase and is never logged.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Protocol
from urllib.parse import quote

import httpx

from app.config import Settings, get_settings


class StorageError(RuntimeError):
    """The storage backend failed in a way a retry might fix (network, 5xx)."""


class BlobStore(Protocol):
    def put(self, key: str, data: bytes, content_type: str = "image/jpeg") -> None: ...

    def get(self, key: str) -> bytes | None: ...

    def exists(self, key: str) -> bool: ...

    def delete(self, key: str) -> None: ...


def _check_key(key: str) -> str:
    parts = key.split("/")
    if not key or key.startswith("/") or any(part in ("", ".", "..") for part in parts):
        raise ValueError("invalid blob key")
    return key


class LocalBlobStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def _path(self, key: str) -> Path:
        return self.root / _check_key(key)

    def put(self, key: str, data: bytes, content_type: str = "image/jpeg") -> None:
        del content_type
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(path.name + ".tmp")
        temp.write_bytes(data)
        temp.replace(path)

    def get(self, key: str) -> bytes | None:
        path = self._path(key)
        try:
            return path.read_bytes()
        except FileNotFoundError:
            return None

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


class SupabaseBlobStore:
    """Supabase Storage over its REST API, authenticated with the service-role key."""

    def __init__(
        self,
        url: str,
        service_key: str,
        bucket: str,
        *,
        transport: httpx.BaseTransport | None = None,
        timeout_s: float = 20.0,
    ) -> None:
        self.base = url.rstrip("/") + "/storage/v1"
        self.bucket = bucket
        self._client = httpx.Client(
            transport=transport,
            timeout=timeout_s,
            headers={"Authorization": f"Bearer {service_key}", "apikey": service_key},
        )

    def _object(self, key: str, *, authenticated: bool = False) -> str:
        scope = "object/authenticated" if authenticated else "object"
        return f"{self.base}/{scope}/{quote(self.bucket)}/{quote(_check_key(key))}"

    def _send(self, method: str, url: str, **kwargs: object) -> httpx.Response:
        try:
            return self._client.request(method, url, **kwargs)  # type: ignore[arg-type]
        except httpx.HTTPError as error:
            raise StorageError(
                f"Supabase Storage {method} failed: {type(error).__name__}"
            ) from None

    @staticmethod
    def _missing(response: httpx.Response) -> bool:
        if response.status_code == 404:
            return True
        # Storage answers a missing object with 400 and {"statusCode": "404"}.
        if response.status_code == 400:
            try:
                body = response.json()
            except ValueError:
                return False
            return str(body.get("statusCode")) == "404" or body.get("error") == "not_found"
        return False

    def _fail(self, method: str, response: httpx.Response) -> StorageError:
        return StorageError(f"Supabase Storage {method} returned {response.status_code}")

    def put(self, key: str, data: bytes, content_type: str = "image/jpeg") -> None:
        response = self._send(
            "POST",
            self._object(key),
            content=data,
            headers={"Content-Type": content_type, "x-upsert": "true", "Cache-Control": "3600"},
        )
        if response.status_code not in (200, 201):
            raise self._fail("upload", response)

    def get(self, key: str) -> bytes | None:
        response = self._send("GET", self._object(key, authenticated=True))
        if response.status_code == 200:
            return response.content
        if self._missing(response):
            return None
        raise self._fail("download", response)

    def exists(self, key: str) -> bool:
        response = self._send("HEAD", self._object(key, authenticated=True))
        if response.status_code == 200:
            return True
        if response.status_code in (400, 404):
            return False
        raise self._fail("check", response)

    def delete(self, key: str) -> None:
        response = self._send("DELETE", self._object(key))
        if response.status_code in (200, 204) or self._missing(response):
            return
        raise self._fail("delete", response)

    def close(self) -> None:
        self._client.close()


_lock = threading.Lock()
_stores: dict[tuple[str, ...], BlobStore] = {}


def make_store(settings: Settings) -> BlobStore:
    if settings.blob_store == "supabase":
        return SupabaseBlobStore(
            settings.supabase_url, settings.supabase_service_role_key, settings.storage_bucket
        )
    return LocalBlobStore(settings.blob_dir)


def get_blob_store() -> BlobStore:
    """The store for the current settings, reused across requests."""
    settings = get_settings()
    key = (
        settings.blob_store,
        str(settings.blob_dir),
        settings.supabase_url,
        settings.storage_bucket,
        settings.supabase_service_role_key,
    )
    with _lock:
        store = _stores.get(key)
        if store is None:
            store = make_store(settings)
            _stores[key] = store
        return store


def reset_blob_stores() -> None:
    with _lock:
        for store in _stores.values():
            if isinstance(store, SupabaseBlobStore):
                store.close()
        _stores.clear()
