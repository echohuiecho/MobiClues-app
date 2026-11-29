from app.config import load_settings


def test_weights_sum_to_one_and_tiers_meet() -> None:
    settings = load_settings()
    assert abs(settings.scoring.weight_sum() - 1.0) < 1e-9
    bands = settings.scoring.tiers
    assert bands[0].low == 0.0
    assert bands[-1].high == 10.0
    for earlier, later in zip(bands, bands[1:], strict=False):
        assert earlier.high < later.low or abs(later.low - (earlier.high + 0.1)) < 1e-9
    assert settings.providers["curator"] == "mock"
    assert settings.active_models() == {"text": "mock-text", "image": "mock-image"}
    assert settings.jwt_secret


def test_production_refuses_a_missing_secret(monkeypatch, tmp_path) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("MOBICLUES_ENV", "production")
    monkeypatch.delenv("MOBICLUES_JWT_SECRET", raising=False)
    monkeypatch.setattr("app.config.load_dotenv", lambda *_args, **_kwargs: False)
    try:
        load_settings()
        raised = False
    except RuntimeError:
        raised = True
    assert raised
