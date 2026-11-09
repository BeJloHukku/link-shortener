import pytest
from pydantic import ValidationError

from auth.settings import Settings


@pytest.mark.parametrize(
    "overrides",
    [
        {"AUTH_ALLOWED_ORIGINS": "*"},
        {"AUTH_ALLOWED_ORIGINS": "https://app.example.com"},
        {"AUTH_ALLOWED_ORIGINS": "https://app.example.com."},
        {"AUTH_ISSUER": "https://api.example.com./auth"},
        {"AUTH_ISSUER": "https://api.example。com/auth"},
        {"AUTH_ISSUER": "https://api.exａmple.com/auth"},
        {"AUTH_ALLOWED_ORIGINS": "https://app.example。com"},
        {"AUTH_ALLOWED_ORIGINS": "https://app.ex%61mple.com"},
        {"AUTH_ISSUER": r"https://api.example.com\other/auth"},
        {"AUTH_ALLOWED_ORIGINS": "https://app.my-domain.ru/"},
        {"AUTH_ALLOWED_ORIGINS": "http://app.my-domain.ru"},
        {"AUTH_ISSUER": "http://api.my-domain.ru/auth"},
        {"COOKIE_SECURE": False},
        {"AUTH_DATABASE_URL": None},
        {"AUTH_DATABASE_URL": "sqlite:///auth.db"},
    ],
)
def test_insecure_production_settings_are_rejected(overrides):
    values = {
        "AUTH_ISSUER": "https://api.my-domain.ru/auth",
        "AUTH_ALLOWED_ORIGINS": "https://app.my-domain.ru",
        "AUTH_DATABASE_URL": "postgresql+asyncpg://auth@localhost/auth",
        **overrides,
    }
    with pytest.raises(ValidationError):
        Settings.model_validate(values)


def test_production_settings_accept_multiple_exact_origins():
    settings = Settings(
        AUTH_ISSUER="https://api.my-domain.ru/auth",
        AUTH_ALLOWED_ORIGINS="https://app.my-domain.ru, https://admin.my-domain.ru:8443",
        AUTH_DATABASE_URL="postgresql+asyncpg://auth:secret@localhost/auth",
    )
    assert settings.allowed_origins == (
        "https://app.my-domain.ru",
        "https://admin.my-domain.ru:8443",
    )
    assert settings.cookie_secure
    assert "secret" not in repr(settings)
