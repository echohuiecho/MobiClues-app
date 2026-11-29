import pytest
from scripts.verify_models import missing_ids, verify


def test_mock_providers_skip_the_model_list() -> None:
    assert verify().startswith("skip:")


def test_a_missing_id_is_reported() -> None:
    assert missing_ids(["gemini-3.5-flash"], {"gemini-2.0-flash"}) == ["gemini-3.5-flash"]
    with pytest.raises(SystemExit):
        if missing_ids(["gone"], set()):
            raise SystemExit("missing gemini models: gone")
