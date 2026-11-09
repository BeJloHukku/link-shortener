import os
from typing import (
    Literal,
    Self,
)
from urllib.parse import (
    SplitResult,
    urlsplit,
)

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    model_validator,
)
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


class Settings(BaseModel):
    model_config = ConfigDict(extra="ignore", hide_input_in_errors=True)

    environment: Literal["dev", "prod"] = Field(default="prod", alias="AUTH_ENV")
    database_url: SecretStr | None = Field(default=None, alias="AUTH_DATABASE_URL")
    issuer: str = Field(alias="AUTH_ISSUER")
    origins: str = Field(alias="AUTH_ALLOWED_ORIGINS")
    cookie_secure: bool = Field(default=True, alias="COOKIE_SECURE")
    access_ttl_seconds: int = Field(default=900, ge=1, le=900, alias="ACCESS_TTL_SECONDS")
    session_ttl_seconds: int = Field(default=2592000, ge=1, le=2592000, alias="SESSION_TTL_SECONDS")

    @classmethod
    def from_env(cls) -> Self:
        return cls.model_validate(os.environ)

    @property
    def allowed_origins(self) -> tuple[str, ...]:
        return tuple(origin.strip() for origin in self.origins.split(","))

    @model_validator(mode="after")
    def validate_config(self) -> Self:
        production = self.environment == "prod"
        issuer = parse_public_url(self.issuer, production=production)
        if issuer.path != "/auth":
            raise ValueError("AUTH_ISSUER must end in /auth")
        for origin in self.allowed_origins:
            if parse_public_url(origin, production=production).path:
                raise ValueError("AUTH_ALLOWED_ORIGINS entries must have no path or trailing slash")
        if production and (not self.cookie_secure or self.database_url is None):
            raise ValueError("Production requires secure cookies and AUTH_DATABASE_URL")
        if self.database_url is not None:
            try:
                url = make_url(self.database_url.get_secret_value())
            except ArgumentError, ValueError:
                raise ValueError("Invalid AUTH_DATABASE_URL") from None
            if url.drivername != "postgresql+asyncpg" or not url.database:
                raise ValueError(
                    "AUTH_DATABASE_URL must use postgresql+asyncpg and name a database"
                )
        return self


def parse_public_url(value: str, *, production: bool) -> SplitResult:
    parts = urlsplit(value)
    schemes = ("https",) if production else ("http", "https")
    host = parts.hostname
    if not host or not host.isascii():
        raise ValueError("Expected an ASCII hostname")
    if (
        parts.scheme not in schemes
        or parts.username is not None
        or any(c in "?#*<>%\\" or c.isspace() or not c.isprintable() for c in value)
        or parts.port == 0
    ):
        raise ValueError("Expected an explicit HTTP(S) URL without credentials, query or fragment")
    if production and f".{host.rstrip('.')}".endswith(
        (
            ".localhost",
            ".example",
            ".invalid",
            ".test",
            ".example.com",
            ".example.net",
            ".example.org",
        )
    ):
        raise ValueError("Production requires a real domain")
    return parts
