from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import (
    UTC,
    datetime,
    timedelta,
)
from hashlib import sha256
from re import fullmatch
from secrets import token_urlsafe
from typing import Protocol

from shortener.errors import (
    InvalidInput,
    Unauthorized,
)

SESSION_TTL = timedelta(days=7)


class LoginTaken(Exception):
    pass


@dataclass(frozen=True)
class Account:
    id: int
    login: str


@dataclass(frozen=True)
class Credentials:
    account: Account
    password_hash: str


class AccountRepository(Protocol):
    async def add_account(self, login: str, password_hash: str, now: datetime) -> Account: ...

    async def credentials_by_login(self, login: str) -> Credentials | None: ...

    async def add_session(
        self, token_hash: bytes, user_id: int, now: datetime, expires_at: datetime
    ) -> None: ...

    async def session_owner(self, token_hash: bytes, now: datetime) -> int | None: ...


class PasswordHasher(Protocol):
    async def hash(self, password: str) -> str: ...

    async def verify(self, password: str, password_hash: str | None) -> bool: ...


def validate_credentials(login: str, password: str) -> None:
    if not 1 <= len(login) <= 80 or any(char.isspace() or not char.isprintable() for char in login):
        raise InvalidInput("Login must contain 1–80 printable characters without whitespace.")
    if not 1 <= len(password) <= 128:
        raise InvalidInput("Password must contain 1–128 characters.")
    try:
        password.encode("utf-8")
    except UnicodeEncodeError as error:
        raise InvalidInput("Password must be valid Unicode.") from error


class Accounts:
    def __init__(
        self,
        transaction: Callable[[], AbstractAsyncContextManager[AccountRepository]],
        passwords: PasswordHasher,
    ) -> None:
        self._transaction = transaction
        self._passwords = passwords

    async def register(self, login: str, password: str) -> Account:
        validate_credentials(login, password)
        password_hash = await self._passwords.hash(password)
        async with self._transaction() as accounts:
            return await accounts.add_account(login, password_hash, datetime.now(UTC))

    async def login(self, login: str, password: str) -> tuple[Account, str]:
        validate_credentials(login, password)
        async with self._transaction() as accounts:
            credentials = await accounts.credentials_by_login(login)
        password_hash = credentials.password_hash if credentials else None
        if not await self._passwords.verify(password, password_hash) or credentials is None:
            raise Unauthorized("Invalid login or password.")

        token = token_urlsafe(32)
        now = datetime.now(UTC)
        async with self._transaction() as accounts:
            await accounts.add_session(
                sha256(token.encode("ascii")).digest(),
                credentials.account.id,
                now,
                now + SESSION_TTL,
            )
        return credentials.account, token

    async def authenticated_user(self, token: str | None) -> int:
        if token is not None and fullmatch(r"[A-Za-z0-9_-]{43}", token):
            async with self._transaction() as accounts:
                user_id = await accounts.session_owner(
                    sha256(token.encode("ascii")).digest(), datetime.now(UTC)
                )
            if user_id is not None:
                return user_id
        raise Unauthorized("A valid session is required.")
