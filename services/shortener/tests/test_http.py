from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url

from shortener.main import create_app


def test_health_and_unauthenticated_access():
    database = make_url("postgresql+asyncpg://localhost/shortener")
    with TestClient(create_app(database)) as client:
        response = client.get("/internal/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
        assert client.get("/api/links").status_code == 401
        assert (
            client.post("/api/links", json={"target_url": "https://example.com"}).status_code == 401
        )
        invalid_json = {"content": b"{", "headers": {"content-type": "application/json"}}
        assert client.post("/api/links", **invalid_json).status_code == 401

        for body in (
            b'{"login": 1}',
            b'{"login":"owner","password":"\xff"}',
            rb'{"login":"owner","password":"\ud800"}',
        ):
            response = client.post(
                "/api/auth/register", content=body, headers={"content-type": "application/json"}
            )
            assert response.status_code == 400
            assert response.json().keys() == {"error", "message"}


def test_openapi_documents_api_responses():
    schema = create_app().openapi()
    for path, method, expected in (
        ("/api/auth/register", "post", {"201", "400", "409"}),
        ("/api/auth/login", "post", {"200", "400", "401"}),
        ("/api/links", "get", {"200", "401"}),
        ("/api/links", "post", {"201", "400", "401", "409", "503"}),
    ):
        responses = schema["paths"][path][method]["responses"]
        assert responses.keys() == {*expected, "default"}
        for status in expected - {"200", "201"}:
            body = responses[status]["content"]["application/json"]["schema"]
            assert body == {"$ref": "#/components/schemas/ErrorBody"}
    create_body = schema["paths"]["/api/links"]["post"]["requestBody"]
    assert create_body["content"]["application/json"]["schema"]["required"] == ["target_url"]
    assert set(schema["components"]["schemas"]["ErrorBody"]["required"]) == {"error", "message"}
