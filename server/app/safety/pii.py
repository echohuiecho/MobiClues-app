from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path
from typing import Protocol

from PIL import Image

from app.api.errors import APIError
from app.config import SERVER_ROOT

_PATTERNS_PATH = SERVER_ROOT.parent / "contracts" / "pii_patterns.json"


class TextReader(Protocol):
    def read(self, image: Image.Image) -> list[str]: ...


class Pattern:
    def __init__(self, name: str, expression: str, luhn: bool) -> None:
        self.name = name
        self.expression = re.compile(expression, re.IGNORECASE)
        self.luhn = luhn


def load_patterns(path: Path | None = None) -> list[Pattern]:
    raw = json.loads((path or _PATTERNS_PATH).read_text(encoding="utf-8"))
    return [Pattern(item["name"], item["regex"], bool(item["luhn"])) for item in raw["patterns"]]


def luhn_ok(value: str) -> bool:
    digits = [int(character) for character in value if character.isdigit()]
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for index, digit in enumerate(reversed(digits)):
        if index % 2 == 1:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10 == 0


def find_pii(text: str, patterns: list[Pattern] | None = None) -> str | None:
    compiled = patterns if patterns is not None else load_patterns()
    for pattern in compiled:
        match = pattern.expression.search(text)
        if match is None:
            continue
        if pattern.luhn and not luhn_ok(match.group(0)):
            continue
        return pattern.name
    return None


def reject_pii(texts: list[str], patterns: list[Pattern] | None = None) -> None:
    for text in texts:
        kind = find_pii(text, patterns)
        if kind is not None:
            raise APIError(
                422,
                "PII_DETECTED",
                "Personal information was detected",
                detail="Retake the photo without an identity number, phone, or email.",
            )


class AppleVisionReader:
    def read(self, image: Image.Image) -> list[str]:
        try:
            from ocrmac import ocrmac  # type: ignore[import-not-found]
        except ImportError:
            return []
        with tempfile.NamedTemporaryFile(suffix=".jpg") as handle:
            image.convert("RGB").save(handle.name, format="JPEG")
            rows = ocrmac.OCR(handle.name).recognize()
        return [str(row[0]) for row in rows if row]
