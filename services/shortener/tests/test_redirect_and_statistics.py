import asyncio
import os
import socket
import subprocess
import sys
from contextlib import asynccontextmanager
from datetime import (
    UTC,
    datetime,
)
from pathlib import Path
from time import (
    monotonic,
    sleep,
)
from uuid import uuid4

import pytest
from aio_pika import (
    DeliveryMode,
    Message,
    connect,
)
from fastapi.testclient import TestClient
from helpers import (
    register_and_login,
    sql,
)
from redis.asyncio import Redis
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import (
    async_sessionmaker,
    create_async_engine,
)

from shortener.events import ClickEvent
from shortener.infrastructure.rabbitmq import (
    CLICK_QUEUE,
    ClickMessage,
    declare_click_queue,
)
from shortener.links.infrastructure.repository import SqlLinks
from shortener.main import create_app
from shortener.statistics.application import Statistics
from shortener.statistics.infrastructure.repository import SqlStatistics

pytestmark = pytest.mark.docker
CODE = "metrics"
INITIAL = "https://example.com/previous"
CURRENT = "https://example.com/current"


def seed_link(client):
    register_and_login(client, {"login": "owner", "password": "owner-passphrase"})
    response = client.post("/api/links", json={"target_url": INITIAL, "code": CODE})
    assert response.status_code == 201
    return response.json()["id"]


async def cache_value(url):
    async with Redis.from_url(url) as cache:
        return await cache.get(f"redirect:{CODE}")


async def replay_clicks(broker):
    async with await connect(broker) as connection:
        channel = await connection.channel()
        queue = await declare_click_queue(channel)
        events = []
        for _ in range(2):
            message = await queue.get(timeout=3)
            assert message.delivery_mode == DeliveryMode.PERSISTENT
            await message.ack()
            events.append(ClickMessage.model_validate_json(message.body))

        # Deliver the duplicate before a second unique event. Once the second
        # event is counted, the worker has handled the duplicate as well.
        for event in (events[0], events[0], events[1]):
            await channel.default_exchange.publish(
                Message(event.model_dump_json().encode("utf-8"), content_type="application/json"),
                routing_key=CLICK_QUEUE,
            )
        return events


def wait_for_click_count(client, worker, count):
    deadline = monotonic() + 8
    while monotonic() < deadline:
        assert worker.poll() is None, "Click worker exited before recording the events"
        response = client.get(f"/api/links/{CODE}/stats")
        assert response.status_code == 200
        versions = response.json()["versions"]
        if sum(version["click_count"] for version in versions) >= count:
            return response.json()
        sleep(0.05)
    pytest.fail("Click counts did not reach the expected total")


def test_public_redirect_cache_and_idempotent_worker(
    migrated_database, redis_endpoint, rabbitmq_endpoint, monkeypatch
):
    with TestClient(create_app()) as owner, TestClient(create_app()) as visitor:
        link_id = seed_link(owner)
        version_id = sql(
            migrated_database,
            "INSERT INTO link_versions (link_id, version_no, target_url, created_at) "
            "VALUES (:id, 2, :url, now()) RETURNING version_id",
            {"id": link_id, "url": CURRENT},
        )[0][0]
        assert visitor.get(f"/api/links/{CODE}/stats").status_code == 401
        assert visitor.get("/missing", follow_redirects=False).status_code == 404
        assert asyncio.run(cache_value(redis_endpoint)) is None

        def check_redirect():
            response = visitor.get(f"/{CODE}", follow_redirects=False)
            assert response.status_code == 302
            assert response.headers["location"] == CURRENT
            assert response.headers["cache-control"] == "no-store"

        check_redirect()
        assert asyncio.run(cache_value(redis_endpoint)) is not None
        with monkeypatch.context() as patch:
            patch.setattr(SqlLinks, "find_redirect", lambda *_args: pytest.fail("Cache missed"))
            check_redirect()

        events = asyncio.run(replay_clicks(rabbitmq_endpoint))
        assert events[0].event_id != events[1].event_id
        for event in events:
            assert event.version_id == version_id
            assert event.occurred_at.utcoffset().total_seconds() == 0

        root = Path(__file__).resolve().parents[1]
        with subprocess.Popen(
            [sys.executable, "-m", "shortener.worker"],
            cwd=root,
            env={**os.environ, "PYTHONPATH": str(root / "src")},
        ) as worker:
            try:
                stats = wait_for_click_count(owner, worker, 2)
            finally:
                worker.terminate()
                try:
                    worker.wait(timeout=6)
                except subprocess.TimeoutExpired:
                    worker.kill()
                    raise

        assert worker.returncode == 0
        assert stats["code"] == CODE
        first, second = stats["versions"]
        assert first["target_url"] == INITIAL and first["click_count"] == 0
        assert second == {"version_id": version_id, "target_url": CURRENT, "click_count": 2}
        assert sql(migrated_database, "SELECT count(*) FROM click_events") == [(2,)]

        register_and_login(visitor, {"login": "other", "password": "other-passphrase"})
        assert visitor.get(f"/api/links/{CODE}/stats").status_code == 404
        assert owner.get("/api/links/missing/stats").status_code == 404
        sql(migrated_database, "UPDATE links SET deleted_at = now()")
        assert owner.get(f"/api/links/{CODE}/stats").status_code == 404


def test_redirect_requires_broker_confirmation(migrated_database, monkeypatch):
    with socket.socket() as blocked:
        # Keep allocated ports closed to connections, so there is no Redis
        # hit and no broker listening even on hosts with the dev stand running.
        blocked.bind(("127.0.0.1", 0))
        port = blocked.getsockname()[1]
        monkeypatch.setenv("RABBITMQ_URL", f"amqp://127.0.0.1:{port}/")
        monkeypatch.setenv("REDIS_URL", f"redis://127.0.0.1:{port}/0")
        with TestClient(create_app()) as client:
            seed_link(client)
            response = client.get(f"/{CODE}", follow_redirects=False)
        assert response.status_code == 503
        assert "location" not in response.headers
        assert response.json()["error"] == "publication_unavailable"
    assert sql(migrated_database, "SELECT count(*) FROM click_events") == [(0,)]


def test_record_click_rollback_and_concurrent_replay(migrated_database):
    with TestClient(create_app()) as client:
        seed_link(client)
    version_id = sql(migrated_database, "SELECT version_id FROM link_versions")[0][0]
    event = ClickEvent(uuid4(), version_id, datetime.now(UTC))

    async def record():
        engine = create_async_engine(migrated_database)
        session_factory = async_sessionmaker(engine)

        @asynccontextmanager
        async def transaction():
            async with session_factory.begin() as session:
                yield SqlStatistics(session)

        try:
            statistics = Statistics(transaction)
            sql_statement = (
                "ALTER TABLE link_versions ADD CONSTRAINT prevent_click CHECK (click_count = 0)"
            )
            async with engine.begin() as connection:
                await connection.exec_driver_sql(sql_statement)
            with pytest.raises(IntegrityError):
                await statistics.record_click(event)
            async with engine.begin() as connection:
                rows = await connection.exec_driver_sql("SELECT count(*) FROM click_events")
                assert rows.scalar_one() == 0
                await connection.exec_driver_sql(
                    "ALTER TABLE link_versions DROP CONSTRAINT prevent_click"
                )
            other = ClickEvent(uuid4(), version_id, datetime.now(UTC))
            await asyncio.gather(*(statistics.record_click(item) for item in (event, other, event)))
        finally:
            await engine.dispose()

    asyncio.run(record())
    assert sql(migrated_database, "SELECT click_count FROM link_versions") == [(2,)]
    assert sql(migrated_database, "SELECT count(*) FROM click_events") == [(2,)]
