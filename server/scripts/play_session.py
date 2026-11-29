"""Play three capture rounds and name the artifact."""

from __future__ import annotations

import argparse
import io
import json
import uuid
from typing import Any

import httpx
from PIL import Image


def _jpeg() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (32, 32), (200, 160, 90)).save(buffer, format="JPEG")
    return buffer.getvalue()


def _meta() -> str:
    return json.dumps(
        {
            "exif_stripped": True,
            "faces_checked": True,
            "faces_found": 0,
            "pii_checked": True,
            "client_version": "1.0.0",
            "sanitize_ms": 1,
        }
    )


def play(client: Any, answer: str) -> dict[str, Any]:
    device = str(uuid.uuid4())
    signed = client.post("/v1/auth/device", json={"device_id": device, "display_name": "Explorer"})
    signed.raise_for_status()
    headers = {"Authorization": f"Bearer {signed.json()['token']}"}
    client.post("/v1/consent", headers=headers).raise_for_status()
    started = client.post(
        "/v1/sessions",
        json={"theme": "food-culture"},
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
    )
    started.raise_for_status()
    session = started.json()
    version = int(session["version"])
    session_id = session["id"]
    photo = _jpeg()
    for _ in range(3):
        turn = client.post(
            f"/v1/sessions/{session_id}/turns/capture",
            files={"image": ("probe.jpg", photo, "image/jpeg")},
            data={"meta": _meta()},
            headers={
                **headers,
                "Idempotency-Key": str(uuid.uuid4()),
                "If-Match": f'"{version}"',
            },
        )
        turn.raise_for_status()
        version = int(turn.json()["session"]["version"])
    guessed = client.post(
        f"/v1/sessions/{session_id}/guess",
        json={"text": answer},
        headers={
            **headers,
            "Idempotency-Key": str(uuid.uuid4()),
            "If-Match": f'"{version}"',
        },
    )
    guessed.raise_for_status()
    reveal = guessed.json()["reveal"]
    if not isinstance(reveal, dict):
        raise RuntimeError("the session did not reveal an artifact")
    return reveal


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--answer", required=True)
    args = parser.parse_args()
    with httpx.Client(base_url=args.base_url, timeout=120) as client:
        reveal = play(client, args.answer)
    print(reveal["artifact"]["name"])


if __name__ == "__main__":
    main()
