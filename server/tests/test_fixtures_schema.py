import json
from pathlib import Path
from typing import Any

import yaml
from app.config import SERVER_ROOT

SPEC_PATH = SERVER_ROOT.parent / "contracts" / "openapi.yaml"
FIXTURES = SERVER_ROOT.parent / "contracts" / "fixtures"

PAYLOADS = {
    "payload_health.json": "HealthStatus",
    "payload_meta.json": "ServerMeta",
    "payload_auth.json": "AuthResponse",
    "payload_session.json": "Session",
    "payload_session_learning.json": "Session",
    "payload_session_fresh.json": "Session",
    "payload_session_won.json": "Session",
    "payload_turn_capture.json": "TurnResult",
    "payload_turn_fusion.json": "TurnResult",
    "payload_turn_evaluate.json": "TurnResult",
    "payload_guess_correct.json": "GuessResult",
    "payload_guess_incorrect.json": "GuessResult",
    "payload_reveal.json": "Reveal",
    "payload_messages.json": "MessagePage",
    "payload_message.json": "Message",
    "payload_inventory.json": "ItemPage",
    "payload_item.json": "Item",
    "payload_item_detail.json": "ItemDetail",
    "payload_mug.json": "Item",
    "payload_trade.json": "Trade",
    "payload_trades.json": "TradeList",
    "payload_client_checks.json": "ClientChecks",
}


def _resolve(spec: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    if "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[-1]
        return spec["components"]["schemas"][name]
    return schema


def _validate(spec: dict[str, Any], schema: dict[str, Any], value: Any, path: str) -> None:
    schema = _resolve(spec, schema)
    if "anyOf" in schema:
        errors: list[str] = []
        for branch in schema["anyOf"]:
            try:
                _validate(spec, branch, value, path)
            except AssertionError as exc:
                errors.append(str(exc))
            else:
                return
        raise AssertionError(f"{path} matched no branch: {errors}")
    if value is None:
        if schema.get("type") == "null":
            return
        raise AssertionError(f"{path} is null")
    if schema.get("enum") is not None:
        assert value in schema["enum"], f"{path} not in {schema['enum']}"
    kind = schema.get("type")
    if kind == "array":
        assert isinstance(value, list), path
        for index, item in enumerate(value):
            _validate(spec, schema["items"], item, f"{path}[{index}]")
        return
    if kind == "object" or "properties" in schema:
        assert isinstance(value, dict), path
        for key in schema.get("required", []):
            assert key in value, f"{path} missing {key}"
        for key, prop in schema.get("properties", {}).items():
            if key in value:
                _validate(spec, prop, value[key], f"{path}.{key}")
        return
    if kind == "integer":
        assert isinstance(value, int) and not isinstance(value, bool), path
    elif kind == "number":
        assert isinstance(value, int | float) and not isinstance(value, bool), path
    elif kind == "string":
        assert isinstance(value, str), path
    elif kind == "boolean":
        assert isinstance(value, bool), path


def test_fixtures_match_the_generated_schema() -> None:
    spec = yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))
    schemas = spec["components"]["schemas"]
    for name, schema_name in PAYLOADS.items():
        payload = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
        _validate(spec, schemas[schema_name], payload, name)
    for path in sorted(Path(FIXTURES).glob("problem_*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        _validate(spec, schemas["Problem"], payload, path.name)
