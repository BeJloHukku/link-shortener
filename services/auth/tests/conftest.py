import pytest
from fastapi import (
    FastAPI,
    Request,
)
from fastapi.testclient import TestClient

from auth.api.dependencies import read_bearer
from auth.api.schemas import RegisterRequest
from auth.application.exceptions import InvalidToken
from auth.main import create_app
from auth.settings import Settings

DEV_ORIGIN = "http://localhost:3000"


@pytest.fixture
def settings() -> Settings:
    return Settings(
        AUTH_ENV="dev",
        AUTH_ISSUER="http://localhost:8001/auth",
        AUTH_ALLOWED_ORIGINS=DEV_ORIGIN,
        COOKIE_SECURE=False,
    )


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture
def client(app: FastAPI):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def auth_client(app: FastAPI):
    @app.post("/auth/probe")
    async def probe(_body: RegisterRequest):
        return {"status": "ok"}

    @app.get("/auth/bearer-probe")
    async def bearer_probe(request: Request):
        if read_bearer(request) != "valid.token":
            raise InvalidToken
        return {"status": "ok"}

    with TestClient(app) as test_client:
        yield test_client
