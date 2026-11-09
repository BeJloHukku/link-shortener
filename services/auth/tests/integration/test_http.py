from unittest.mock import (
    AsyncMock,
    Mock,
)

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from auth.api.middleware import MAX_BODY_BYTES

ORIGIN = "http://localhost:3000"
CREDENTIALS = {"email": "user@example.com", "password": "unique passphrase"}


def test_liveness_without_database(client):
    assert client.get("/health/live").json() == {"status": "ok"}
    assert client.get("/api/v1/auth/").json() == {"status": "ok"}
    response = client.get("/health/ready")
    assert response.status_code == 503
    assert response.json()["code"] == "service_unavailable"


def test_readiness_and_shutdown(settings, monkeypatch):
    connection = Mock(execute=AsyncMock())
    engine = Mock(dispose=AsyncMock())
    connection_context = engine.connect.return_value
    connection_context.__aenter__ = AsyncMock(return_value=connection)
    connection_context.__aexit__ = AsyncMock(return_value=False)
    db_url = "postgresql+asyncpg://auth@localhost/auth"
    monkeypatch.setenv("AUTH_ENV", settings.environment)
    monkeypatch.setenv("AUTH_ISSUER", settings.issuer)
    monkeypatch.setenv("AUTH_ALLOWED_ORIGINS", settings.origins)
    monkeypatch.setenv("AUTH_DATABASE_URL", db_url)
    create_engine = Mock(return_value=engine)
    monkeypatch.setattr("auth.main.create_engine", create_engine)

    from auth.main import create_app  # pylint: disable=import-outside-toplevel

    with TestClient(create_app()) as client:
        create_engine.assert_called_once_with(db_url)
        assert client.get("/health/ready").json() == {"status": "ok"}
        assert str(connection.execute.await_args.args[0]) == "SELECT 1"
        connection.execute.side_effect = OperationalError(None, None, OSError("private info"))
        response = client.get("/health/ready")
        assert response.status_code == 503
        assert "private info" not in response.text
    engine.dispose.assert_awaited_once()


@pytest.mark.parametrize("origin", [None, "null", "https://localhost:3000", ORIGIN + ".evil.test"])
def test_post_and_preflight_reject_untrusted_origins(auth_client, origin):
    headers = {} if origin is None else {"Origin": origin}
    post = auth_client.post("/auth/probe", json=CREDENTIALS, headers=headers)
    preflight = auth_client.options(
        "/auth/probe", headers={**headers, "Access-Control-Request-Method": "POST"}
    )
    for response in (post, preflight):
        assert response.status_code == 403
        assert response.json()["code"] == "origin_not_allowed"
        assert response.headers["Cache-Control"] == "no-store"
        assert "Origin" in response.headers["Vary"]
        assert not any(key.startswith("access-control-allow") for key in response.headers)


def test_allowed_preflight_and_json_post(auth_client):
    headers = {"Origin": ORIGIN}
    preflight = auth_client.options(
        "/auth/probe",
        headers={
            **headers,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,authorization",
        },
    )
    assert preflight.status_code == 204
    assert preflight.content == b""

    response = auth_client.post("/auth/probe", json=CREDENTIALS, headers=headers)
    assert response.status_code == 200
    for item in (preflight, response):
        assert item.headers["Access-Control-Allow-Origin"] == ORIGIN
        assert item.headers["Access-Control-Allow-Credentials"] == "true"


def test_post_checks_size_before_origin_and_media_type_before_body(auth_client):
    too_large = auth_client.post("/auth/probe", content=iter([b"x" * MAX_BODY_BYTES, b"x"]))
    assert too_large.status_code == 413
    wrong_media = auth_client.post("/auth/probe", content=b"{}", headers={"Origin": ORIGIN})
    assert wrong_media.status_code == 415
    invalid_body = auth_client.post(
        "/auth/probe", json={**CREDENTIALS, "password": "secret"}, headers={"Origin": ORIGIN}
    )
    assert invalid_body.status_code == 422
    assert invalid_body.json()["code"] == "invalid_input"
    assert "secret" not in invalid_body.text


@pytest.mark.parametrize(
    "headers",
    [
        [],
        [("Authorization", "Basic abc")],
        [("Authorization", "Bearer a, Bearer b")],
        [("Authorization", "Bearer a"), ("Authorization", "Bearer b")],
        [("Authorization", "Bearer signed.but.invalid")],
    ],
)
def test_bearer_error_has_challenge_without_echoing_token(auth_client, headers):
    response = auth_client.get("/auth/bearer-probe", headers=headers)
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.json()["code"] == "invalid_token"
    assert "signed.but.invalid" not in response.text


def test_valid_bearer(auth_client):
    response = auth_client.get(
        "/auth/bearer-probe", headers={"Authorization": "Bearer valid.token", "Origin": ORIGIN}
    )
    assert response.status_code == 200
    assert response.headers["Access-Control-Expose-Headers"] == "WWW-Authenticate"


@pytest.mark.parametrize(
    "encoding", ["utf-8", "utf-16", "utf-16-le", "utf-32", "utf-32-be", "latin-1"]
)
def test_auth_post_accepts_only_utf8(auth_client, encoding):
    content = '{"email":"user@example.com","password":"café unique passphrase"}'
    response = auth_client.post(
        "/auth/probe",
        content=content.encode(encoding),
        headers={"Origin": ORIGIN, "Content-Type": "application/json"},
    )
    if encoding == "utf-8":
        assert response.status_code == 200
    else:
        assert response.status_code == 422
        assert response.json()["code"] == "invalid_input"


def test_unexpected_auth_error_keeps_headers_without_exposing_details(app):
    @app.get("/auth/fault")
    async def fault():
        raise RuntimeError("private information")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/auth/fault", headers={"Origin": ORIGIN})
    assert response.status_code == 500
    assert response.json()["code"] == "internal_error"
    assert "private information" not in response.text
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["Access-Control-Allow-Origin"] == ORIGIN
    assert response.headers["Access-Control-Allow-Credentials"] == "true"
    assert "Origin" in response.headers["Vary"]
