from collections.abc import Callable
from datetime import datetime
from types import TracebackType
from typing import (
    Protocol,
    Self,
)
from uuid import UUID

from auth.application import dto


class UserRepository(Protocol):
    """Use normalized email; enforce uniqueness in the database; never commit."""

    async def get_by_id(self, user_id: UUID) -> dto.UserCredentialsDTO | None: ...

    async def get_by_email(self, email: str) -> dto.UserCredentialsDTO | None: ...

    async def add(self, user: dto.UserCredentialsDTO) -> None: ...


class SessionRepository(Protocol):
    """Session and refresh records in the UoW transaction; never commit here."""

    async def add(self, session: dto.SessionDTO) -> None: ...

    async def get_for_update(self, session_id: UUID) -> dto.SessionDTO | None:
        """Lock the session until transaction end, for both refresh and logout."""
        ...

    async def add_refresh(self, token: dto.RefreshTokenDTO) -> None: ...

    async def get_refresh(self, jti: UUID) -> dto.RefreshTokenDTO | None:
        """Include consumed tokens; caller must hold the session lock."""
        ...

    async def mark_refresh_used(
        self,
        jti: UUID,
        *,
        used_at: datetime,
        replaced_by_jti: UUID,
    ) -> None: ...

    async def revoke(self, session_id: UUID, *, revoked_at: datetime) -> None:
        """Idempotently revoke a locked session, preserving an existing revocation."""
        ...


class PasswordHasher(Protocol):
    async def hash(self, password: str) -> str: ...

    async def verify(self, password: str, password_hash: str) -> bool:
        """Return False on mismatch; infrastructure failures must propagate."""
        ...


class TokenService(Protocol):
    """Sign/verify JWTs using trusted configuration, without database access."""

    async def issue_pair(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        refresh_jti: UUID,
        issued_at: datetime,
        session_expires_at: datetime,
    ) -> dto.TokenPairDTO:
        """Generate an access jti; cap both token lifetimes at session expiry."""
        ...

    async def verify_access(self, token: str) -> dto.AccessClaimsDTO: ...

    async def verify_refresh(self, token: str) -> dto.RefreshClaimsDTO: ...

    async def verify_refresh_for_logout(self, token: str) -> dto.RefreshClaimsDTO:
        """Allow expired refresh; keep all other JWT checks mandatory."""
        ...

    async def get_jwks(self) -> dto.JWKSDTO:
        """Return trusted public keys independently of database availability."""
        ...


class UnitOfWork(Protocol):
    """Repositories share one session; exit rolls back uncommitted work and closes it.

    Commit is explicit. Exceptions propagate, including commit failures.
    Use a separate context per operation, never concurrently across requests.
    All datetime arguments supplied to ports must be timezone-aware UTC values.
    """

    users: UserRepository
    sessions: SessionRepository

    async def __aenter__(self) -> Self: ...

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None: ...

    async def commit(self) -> None: ...

    async def rollback(self) -> None: ...


type UnitOfWorkFactory = Callable[[], UnitOfWork]
