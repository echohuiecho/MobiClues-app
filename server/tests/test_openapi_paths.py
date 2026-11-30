from app.main import app

REQUIRED = {
    ("/healthz", "get"),
    ("/v1/meta", "get"),
    ("/v1/auth/device", "post"),
    ("/v1/consent", "post"),
    ("/v1/sessions", "post"),
    ("/v1/sessions/{id}", "get"),
    ("/v1/sessions/{id}/turns/capture", "post"),
    ("/v1/sessions/{id}/turns/fusion", "post"),
    ("/v1/sessions/{id}/turns/evaluate", "post"),
    ("/v1/sessions/{id}/guess", "post"),
    ("/v1/sessions/{id}/messages", "get"),
    ("/v1/sessions/{id}/messages", "post"),
    ("/v1/sessions/{id}/end", "post"),
    ("/v1/inventory", "get"),
    ("/v1/items/{id}", "get"),
    ("/v1/items/{id}", "delete"),
    ("/v1/items/{id}/image", "get"),
    ("/v1/trades", "get"),
    ("/v1/trades", "post"),
    ("/v1/players/{friend_code}/items", "get"),
    ("/v1/trades/{id}/accept", "post"),
    ("/v1/trades/{id}/decline", "post"),
    ("/v1/trades/{id}/cancel", "post"),
    ("/v1/dev/fault", "post"),
}


def test_every_contract_path_is_documented() -> None:
    spec = app.openapi()
    found = {
        (path, method)
        for path, operations in spec["paths"].items()
        for method in operations
        if method in {"get", "post", "put", "delete"}
    }
    assert REQUIRED <= found


def test_the_spec_keeps_the_wire_version_and_documents_bearer_problems() -> None:
    spec = app.openapi()
    info = spec["info"]
    assert info["version"] == "1.0.0"
    assert "server/contracts/CHANGELOG.md" in info["description"]
    scheme = spec["components"]["securitySchemes"]["HTTPBearer"]
    assert scheme["type"] == "http"
    assert scheme["scheme"] == "bearer"
    health = spec["paths"]["/healthz"]["get"]
    assert "security" not in health
    assert health["summary"] != "Health"
    capture = spec["paths"]["/v1/sessions/{id}/turns/capture"]["post"]
    assert {"HTTPBearer": []} in capture["security"]
    problem = capture["responses"]["401"]["content"]["application/json"]["schema"]
    assert problem["$ref"] == "#/components/schemas/Problem"
    sign_in = spec["paths"]["/v1/auth/login"]["post"]
    assert "security" not in sign_in
