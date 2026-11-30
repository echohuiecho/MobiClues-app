import pytest
from app.config import application_database_url, load_settings


def test_application_requires_supabase(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.config.application_database_url", application_database_url)
    monkeypatch.setattr("app.config.load_dotenv", lambda *_args, **_kwargs: False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert load_settings().database_url == "supabase://"
    for url in ("sqlite:///game.db", "postgresql://localhost/game"):
        monkeypatch.setenv("DATABASE_URL", url)
        with pytest.raises(RuntimeError, match="Set DATABASE_URL=supabase"):
            load_settings()
    monkeypatch.setenv("DATABASE_URL", "supabase")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "")
    with pytest.raises(RuntimeError, match="SUPABASE_SERVICE_ROLE_KEY"):
        load_settings()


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


@pytest.mark.sqlite_only
def test_production_refuses_missing_supabase_settings(monkeypatch, tmp_path) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("MOBICLUES_ENV", "production")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "")
    monkeypatch.setattr("app.config.load_dotenv", lambda *_args, **_kwargs: False)
    try:
        load_settings()
        raised = False
    except RuntimeError:
        raised = True
    assert raised
