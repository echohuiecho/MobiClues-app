from types import SimpleNamespace

from app.api.errors import APIError
from app.core.versions import require_version


def _session(status: str = "active", version: int = 3) -> SimpleNamespace:
    return SimpleNamespace(status=status, version=version)


def test_matching_version_is_accepted() -> None:
    require_version(_session(), '"3"')  # type: ignore[arg-type]


def test_a_stale_version_conflicts() -> None:
    try:
        require_version(_session(), '"2"')  # type: ignore[arg-type]
    except APIError as exc:
        assert exc.status == 409
        assert exc.code == "VERSION_CONFLICT"
    else:
        raise AssertionError("expected a conflict")


def test_an_ended_session_is_gone() -> None:
    try:
        require_version(_session(status="ended"), '"3"')  # type: ignore[arg-type]
    except APIError as exc:
        assert exc.status == 410
        assert exc.code == "SESSION_ENDED"
    else:
        raise AssertionError("expected the session to be ended")
