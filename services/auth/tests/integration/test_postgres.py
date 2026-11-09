from datetime import (
    UTC,
    datetime,
    timedelta,
)
from unittest.mock import Mock
from uuid import (
    UUID,
    uuid4,
)

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import (
    DateTime,
    text,
)
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    mapped_column,
)
from testcontainers.community.postgres import PostgresContainer

from auth.infrastructure.db.database import create_engine
from auth.infrastructure.db.session_lock import lock_session
from auth.infrastructure.db.transaction import create_transaction_factory
from auth.main import create_app
from auth.settings import Settings

pytestmark = pytest.mark.docker


class Base(DeclarativeBase):
    pass


class SessionRow(Base):
    __tablename__ = "test_sessions"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    absolute_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


@pytest.fixture(scope="module")
def postgres_url():
    with PostgresContainer("postgres:16-alpine", driver="asyncpg") as postgres:
        yield postgres.get_connection_url()


def test_readiness_with_real_postgres(settings, postgres_url):
    config = Settings.model_validate(
        {**settings.model_dump(by_alias=True), "AUTH_DATABASE_URL": postgres_url}
    )
    with TestClient(create_app(config)) as client:
        assert client.get("/health/ready").json() == {"status": "ok"}


async def test_transaction_rollback_commit_and_session_lock(postgres_url):
    engine = create_engine(postgres_url)
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

        session_factory = async_sessionmaker(engine)
        user_repository, session_repository = Mock(), Mock()
        transactions = create_transaction_factory(
            session_factory, user_repository, session_repository
        )
        session_id = uuid4()
        now = datetime.now(UTC)

        async with transactions() as transaction:
            writer = user_repository.call_args.args[0]
            assert writer is session_repository.call_args.args[0]
            writer.add(
                SessionRow(
                    id=session_id,
                    user_id=uuid4(),
                    created_at=now,
                    absolute_expires_at=now + timedelta(days=1),
                )
            )
            await transaction.commit()

        async with transactions():
            holder = user_repository.call_args.args[0]
            locked = await lock_session(holder, SessionRow, session_id)
            assert locked is not None
            assert locked.revoked_at is None
            async with transactions():
                contender = user_repository.call_args.args[0]
                await contender.execute(text("SET LOCAL lock_timeout = '200ms'"))
                with pytest.raises(DBAPIError) as exc_info:
                    await lock_session(contender, SessionRow, session_id)
                assert exc_info.value.orig.sqlstate == "55P03"

            stored = await holder.get(SessionRow, session_id)
            stored.revoked_at = now
            await holder.flush()

        async with transactions():
            reader = user_repository.call_args.args[0]
            locked = await lock_session(reader, SessionRow, session_id)
            assert locked is not None
            assert locked.revoked_at is None
    finally:
        await engine.dispose()
