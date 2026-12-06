from datetime import datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from shortener.accounts.application import (
    Account,
    Credentials,
    LoginTaken,
)
from shortener.accounts.infrastructure.models import (
    SessionRow,
    UserRow,
)


class SqlAccounts:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add_account(self, login: str, password_hash: str, now: datetime) -> Account:
        query = (
            insert(UserRow)
            .values(login=login, password_hash=password_hash, created_at=now)
            .on_conflict_do_nothing(constraint="uq_users_login")
            .returning(UserRow.user_id)
        )
        user_id = await self._session.scalar(query)
        if user_id is None:
            raise LoginTaken("This login is already registered.")
        return Account(user_id, login)

    async def credentials_by_login(self, login: str) -> Credentials | None:
        user = await self._session.scalar(select(UserRow).where(UserRow.login == login))
        if user is None:
            return None
        return Credentials(Account(user.user_id, user.login), user.password_hash)

    async def add_session(
        self, token_hash: bytes, user_id: int, now: datetime, expires_at: datetime
    ) -> None:
        self._session.add(
            SessionRow(
                token_hash=token_hash, user_id=user_id, created_at=now, expires_at=expires_at
            )
        )

    async def session_owner(self, token_hash: bytes, now: datetime) -> int | None:
        return await self._session.scalar(
            select(SessionRow.user_id).where(
                SessionRow.token_hash == token_hash, SessionRow.expires_at > now
            )
        )
