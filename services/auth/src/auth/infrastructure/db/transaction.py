from collections.abc import Callable
from types import TracebackType
from typing import Self

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
)

from auth.application.ports import (
    SessionRepository,
    UnitOfWorkFactory,
    UserRepository,
)


class SqlAlchemyUnitOfWork:
    """Repositories share a session. Closing it rolls back any uncommitted work."""

    def __init__(
        self,
        session: AsyncSession,
        users: UserRepository,
        sessions: SessionRepository,
    ) -> None:
        self._session = session
        self.users = users
        self.sessions = sessions

    async def __aenter__(self) -> Self:
        await self._session.__aenter__()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        await self._session.__aexit__(exc_type, exc_val, exc_tb)

    async def commit(self) -> None:
        await self._session.commit()

    async def rollback(self) -> None:
        await self._session.rollback()


def create_transaction_factory(
    session_factory: async_sessionmaker[AsyncSession],
    users: Callable[[AsyncSession], UserRepository],
    sessions: Callable[[AsyncSession], SessionRepository],
) -> UnitOfWorkFactory:
    def create_transaction() -> SqlAlchemyUnitOfWork:
        session = session_factory()
        return SqlAlchemyUnitOfWork(session, users(session), sessions(session))

    return create_transaction
