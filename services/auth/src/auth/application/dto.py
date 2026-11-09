from typing import Literal
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
)


class DTO(BaseModel):
    """Immutable values passed between application ports and services."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class UserDTO(DTO):
    id: UUID
    email: str
    created_at: AwareDatetime


class UserCredentialsDTO(UserDTO):
    """Internal user record; never serialize this as an API response."""

    password_hash: str = Field(repr=False)
    is_active: bool


class SessionDTO(DTO):
    id: UUID
    user_id: UUID
    created_at: AwareDatetime
    absolute_expires_at: AwareDatetime
    revoked_at: AwareDatetime | None = None


class RefreshTokenDTO(DTO):
    """Persisted refresh metadata, including previously consumed tokens."""

    jti: UUID
    session_id: UUID
    token_digest: str = Field(repr=False)
    expires_at: AwareDatetime
    used_at: AwareDatetime | None = None
    replaced_by_jti: UUID | None = None


class AccessClaimsDTO(DTO):
    """Verified claims. DTO construction alone does not verify a JWT."""

    sub: UUID
    iss: str
    aud: Literal["links"]
    iat: int = Field(strict=True)
    exp: int = Field(strict=True)
    jti: UUID
    token_type: Literal["access"]


class RefreshClaimsDTO(DTO):
    """Verified refresh claims; database checks remain the service's job."""

    sub: UUID
    iss: str
    aud: Literal["auth:refresh"]
    iat: int = Field(strict=True)
    exp: int = Field(strict=True)
    jti: UUID
    sid: UUID
    token_type: Literal["refresh"]


class TokenPairDTO(DTO):
    """Internal result; the API sends refresh only through its cookie."""

    access_token: str = Field(repr=False)
    refresh_token: str = Field(repr=False)
    issued_at: AwareDatetime
    access_expires_at: AwareDatetime
    refresh_expires_at: AwareDatetime


class PublicJWKDTO(DTO):
    """Public RSA key only; private key parameters are forbidden."""

    kty: Literal["RSA"] = "RSA"
    kid: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    use: Literal["sig"] = "sig"
    alg: Literal["RS256"] = "RS256"
    n: str = Field(pattern=r"^[A-Za-z0-9_-]+$")
    e: Literal["AQAB"] = "AQAB"


class JWKSDTO(DTO):
    keys: tuple[PublicJWKDTO, ...] = Field(min_length=1, max_length=20)
