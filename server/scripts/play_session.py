"""Play three capture rounds and name the artifact."""

from __future__ import annotations

import argparse
import io
import json
import os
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


def supabase_sign_in(url: str, anon_key: str, email: str, password: str) -> str:
    """Sign in like the phone does and return the Supabase access token."""
    response = httpx.post(
        f"{url.rstrip('/')}/auth/v1/token",
        params={"grant_type": "password"},
        headers={"apikey": anon_key},
        json={"email": email, "password": password},
        timeout=30,
    )
    response.raise_for_status()
    return str(response.json()["access_token"])


def play(client: Any, answer: str, token: str) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {token}"}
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
    parser.add_argument("--token", help="A Supabase access token for a MobiClues player")
    parser.add_argument(
        "--email", help="Sign in with Supabase Auth (needs SUPABASE_URL, SUPABASE_ANON_KEY)"
    )
    parser.add_argument("--password")
    args = parser.parse_args()
    token = args.token
    if not token:
        if not (args.email and args.password):
            parser.error("pass --token, or --email and --password")
        token = supabase_sign_in(
            os.environ["SUPABASE_URL"], os.environ["SUPABASE_ANON_KEY"], args.email, args.password
        )
    with httpx.Client(base_url=args.base_url, timeout=120) as client:
        reveal = play(client, args.answer, token)
    print(reveal["artifact"]["name"])


if __name__ == "__main__":
    main()
