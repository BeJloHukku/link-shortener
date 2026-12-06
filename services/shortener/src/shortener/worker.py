import asyncio
import logging
import signal
from contextlib import asynccontextmanager

from aio_pika import connect_robust
from sqlalchemy.ext.asyncio import (
    async_sessionmaker,
    create_async_engine,
)

from shortener.infrastructure.database import database_url
from shortener.infrastructure.rabbitmq import (
    declare_click_queue,
    rabbitmq_url,
)
from shortener.statistics.application import Statistics
from shortener.statistics.infrastructure.consumer import consume_click
from shortener.statistics.infrastructure.repository import SqlStatistics


async def run_worker() -> None:
    engine = create_async_engine(database_url(), hide_parameters=True, pool_pre_ping=True)
    sessions = async_sessionmaker(engine)

    @asynccontextmanager
    async def transaction():
        async with sessions.begin() as session:
            yield SqlStatistics(session)

    statistics = Statistics(transaction)
    try:
        async with await connect_robust(rabbitmq_url(), timeout=5) as connection:
            channel = await connection.channel()
            await channel.set_qos(prefetch_count=1)
            queue = await declare_click_queue(channel)
            async with queue.iterator() as messages:
                async for message in messages:
                    await consume_click(message, statistics)
    finally:
        await engine.dispose()


async def main() -> None:
    worker = asyncio.create_task(run_worker())
    loop = asyncio.get_running_loop()
    loop.add_signal_handler(signal.SIGTERM, worker.cancel)
    try:
        await worker
    except asyncio.CancelledError:
        pass
    finally:
        loop.remove_signal_handler(signal.SIGTERM)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
