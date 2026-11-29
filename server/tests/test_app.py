from app.main import app
from fastapi.testclient import TestClient


def test_health_answers() -> None:
    response = TestClient(app).get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_request_id_is_echoed() -> None:
    response = TestClient(app).get("/healthz", headers={"X-Request-ID": "req-test"})
    assert response.headers["X-Request-ID"] == "req-test"


def test_meta_names_the_active_providers() -> None:
    body = TestClient(app).get("/v1/meta").json()
    assert body["api_version"] == "1.0.0"
    assert body["providers"]["curator"] == "mock"
    assert body["models"]["text"] == "mock-text"
    assert body["upload_limits"]["max_bytes"] == 4194304
    assert body["prompt_versions"]["assessor"] == "v3"


def test_health_is_503_when_the_database_is_down(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr("app.api.meta.database_ok", lambda: False)
    response = TestClient(app).get("/healthz")
    assert response.status_code == 503
    assert response.json()["database"] == "down"
