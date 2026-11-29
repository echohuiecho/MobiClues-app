import pytest
from app.config import reset_settings
from app.db.session import reset_engine


@pytest.fixture(autouse=True)
def _reset_cached_state() -> object:
    yield None
    reset_settings()
    reset_engine()
