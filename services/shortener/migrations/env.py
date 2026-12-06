import asyncio

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import (
    URL,
    Connection,
)
from sqlalchemy.ext.asyncio import create_async_engine

# Import each module's mappings before Alembic reads the shared metadata.
from shortener.accounts.infrastructure import models as account_models  # noqa: F401
from shortener.infrastructure.database import (
    Base,
    database_url,
)
from shortener.links.infrastructure import models as link_models  # noqa: F401
from shortener.statistics.infrastructure import models as statistics_models  # noqa: F401


def run_online(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations(url: URL) -> None:
    engine = create_async_engine(url, poolclass=pool.NullPool, hide_parameters=True)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(run_online)
    finally:
        await engine.dispose()


def run_migrations() -> None:
    url = database_url()
    if context.is_offline_mode():
        context.configure(url=url, target_metadata=Base.metadata, literal_binds=True)
        with context.begin_transaction():
            context.run_migrations()
    else:
        asyncio.run(run_async_migrations(url))


run_migrations()
