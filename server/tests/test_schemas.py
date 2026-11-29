import json
from pathlib import Path

from app.api.schemas import (
    AuthResponse,
    ClientChecks,
    GuessResult,
    HealthStatus,
    Item,
    ItemDetail,
    ItemPage,
    Message,
    MessagePage,
    Problem,
    Reveal,
    ServerMeta,
    Session,
    Trade,
    TradeList,
    TurnResult,
)
from app.config import SERVER_ROOT

FIXTURES = SERVER_ROOT.parent / "contracts" / "fixtures"

MODELS: dict[str, type] = {
    "payload_health.json": HealthStatus,
    "payload_meta.json": ServerMeta,
    "payload_auth.json": AuthResponse,
    "payload_session.json": Session,
    "payload_session_fresh.json": Session,
    "payload_session_won.json": Session,
    "payload_turn_capture.json": TurnResult,
    "payload_turn_fusion.json": TurnResult,
    "payload_turn_evaluate.json": TurnResult,
    "payload_guess_correct.json": GuessResult,
    "payload_guess_incorrect.json": GuessResult,
    "payload_reveal.json": Reveal,
    "payload_messages.json": MessagePage,
    "payload_message.json": Message,
    "payload_inventory.json": ItemPage,
    "payload_item.json": Item,
    "payload_item_detail.json": ItemDetail,
    "payload_mug.json": Item,
    "payload_trade.json": Trade,
    "payload_trades.json": TradeList,
    "payload_client_checks.json": ClientChecks,
}


def test_every_contract_fixture_matches_a_model() -> None:
    for name, model in MODELS.items():
        model.model_validate(json.loads((FIXTURES / name).read_text(encoding="utf-8")))
    problems = sorted(Path(FIXTURES).glob("problem_*.json"))
    assert len(problems) >= 20
    for path in problems:
        Problem.model_validate(json.loads(path.read_text(encoding="utf-8")))
