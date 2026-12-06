import asyncio
import socket
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from fastapi.testclient import TestClient
from helpers import (
    register_and_login,
    sql,
)
from redis.asyncio import Redis

from shortener.links.infrastructure.cache import (
    CACHE_TTL_SECONDS,
    PUT_IF_CURRENT,
    RedisRedirectCache,
)
from shortener.links.infrastructure.repository import SqlLinks
from shortener.main import create_app

pytestmark = pytest.mark.docker
CODE = "edit-link"
PATH = f"/api/links/{CODE}"
INITIAL = "https://example.com/previous"
UPDATED = "https://example.com/updated"


def seed(owner):
    register_and_login(owner, {"login": "owner", "password": "owner-passphrase"})
    response = owner.post("/api/links", json={"target_url": INITIAL, "code": CODE})
    assert response.status_code == 201
    return response.json()


async def cached(url):
    async with Redis.from_url(url) as cache:
        return await cache.mget(f"redirect:{CODE}", f"redirect-generation:{CODE}")


async def delayed_refill(url, payload, generation):
    async with Redis.from_url(url) as cache:
        result = await cache.eval(
            PUT_IF_CURRENT,
            2,
            f"redirect:{CODE}",
            f"redirect-generation:{CODE}",
            generation,
            payload,
            CACHE_TTL_SECONDS,
        )
        assert result is None


def test_owner_can_change_and_delete_without_losing_history(
    migrated_database, redis_endpoint, rabbitmq_endpoint
):
    with TestClient(create_app()) as owner, TestClient(create_app()) as other:
        initial = seed(owner)
        register_and_login(other, {"login": "other", "password": "other-passphrase"})
        assert other.patch(PATH, json={"target_url": UPDATED}).status_code == 404
        assert other.delete(PATH).status_code == 404
        assert other.get(f"{PATH}/stats").status_code == 404
        assert owner.patch(PATH, json={"target_url": "javascript:alert(1)"}).status_code == 400
        assert owner.patch(PATH, json={"target_url": "https://xn--a.com/"}).status_code == 400

        redirect = other.get(f"/{CODE}", follow_redirects=False)
        assert redirect.status_code == 302 and redirect.headers["location"] == INITIAL
        old_payload, old_generation = asyncio.run(cached(redis_endpoint))
        assert old_payload is not None and old_generation is not None

        changed = owner.patch(PATH, json={"target_url": UPDATED})
        assert changed.status_code == 200
        assert changed.json() == {**initial, "target_url": UPDATED}
        assert asyncio.run(cached(redis_endpoint))[0] is None
        # Replay the actual Redis fill command with the generation observed before eviction.
        asyncio.run(delayed_refill(redis_endpoint, old_payload, old_generation))
        assert asyncio.run(cached(redis_endpoint))[0] is None
        redirect = other.get(f"/{CODE}", follow_redirects=False)
        assert redirect.status_code == 302 and redirect.headers["location"] == UPDATED

        stats = owner.get(f"{PATH}/stats").json()
        assert [row["target_url"] for row in stats["versions"]] == [INITIAL, UPDATED]
        current_payload, current_generation = asyncio.run(cached(redis_endpoint))
        assert current_payload is not None and current_generation is not None
        deleted = owner.delete(PATH)
        assert deleted.status_code == 204 and deleted.content == b""
        assert asyncio.run(cached(redis_endpoint))[0] is None
        asyncio.run(delayed_refill(redis_endpoint, current_payload, current_generation))
        assert asyncio.run(cached(redis_endpoint))[0] is None
        assert other.get(f"/{CODE}", follow_redirects=False).status_code == 404
        assert owner.get("/api/links").json() == []
        assert owner.get(f"{PATH}/stats").status_code == 404
        assert owner.patch(PATH, json={"target_url": UPDATED}).status_code == 404
        assert owner.delete(PATH).status_code == 404

    assert sql(
        migrated_database, "SELECT version_no, target_url FROM link_versions ORDER BY 1"
    ) == [
        (1, INITIAL),
        (2, UPDATED),
    ]
    assert sql(migrated_database, "SELECT deleted_at IS NOT NULL FROM links") == [(True,)]


def test_cache_failure_rolls_back_both_mutations(migrated_database, monkeypatch):
    with socket.socket() as blocked:
        blocked.bind(("127.0.0.1", 0))
        port = blocked.getsockname()[1]
        monkeypatch.setenv("REDIS_URL", f"redis://127.0.0.1:{port}/0")
        with TestClient(create_app()) as owner:
            initial = seed(owner)
            for response in (
                owner.patch(PATH, json={"target_url": UPDATED}),
                owner.delete(PATH),
            ):
                assert response.status_code == 503
                assert response.json()["error"] == "cache_invalidation_unavailable"
            assert owner.get("/api/links").json() == [initial]

    assert sql(migrated_database, "SELECT version_no, target_url FROM link_versions") == [
        (1, INITIAL)
    ]
    assert sql(migrated_database, "SELECT deleted_at FROM links") == [(None,)]


@pytest.mark.parametrize("operation", ["change", "delete"])
def test_redirect_waits_for_same_code_mutation_to_commit(
    migrated_database, redis_endpoint, rabbitmq_endpoint, monkeypatch, operation
):
    invalidating = Event()
    release = Event()
    reader_waiting = Event()
    reader_acquired = Event()
    invalidate = RedisRedirectCache.invalidate
    lock_code = SqlLinks.lock_code

    async def pause_before_commit(cache, code):
        await invalidate(cache, code)
        invalidating.set()
        if not await asyncio.to_thread(release.wait, 6):
            pytest.fail("Mutation was not released")

    async def track_reader(repo, code, *, shared=False):
        if shared:
            reader_waiting.set()
        await lock_code(repo, code, shared=shared)
        if shared:
            reader_acquired.set()

    monkeypatch.setattr(RedisRedirectCache, "invalidate", pause_before_commit)
    monkeypatch.setattr(SqlLinks, "lock_code", track_reader)

    with (
        TestClient(create_app()) as owner,
        TestClient(create_app()) as visitor,
        ThreadPoolExecutor(max_workers=2) as workers,
    ):
        seed(owner)
        if operation == "change":
            mutation = workers.submit(owner.patch, PATH, json={"target_url": UPDATED})
        else:
            mutation = workers.submit(owner.delete, PATH)

        try:
            assert invalidating.wait(4)
            reading = workers.submit(visitor.get, f"/{CODE}", follow_redirects=False)
            assert reader_waiting.wait(4)
            assert not reader_acquired.wait(0.15)
        finally:
            release.set()

        assert mutation.result(timeout=5).status_code == (200 if operation == "change" else 204)
        redirect = reading.result(timeout=5)
        if operation == "change":
            assert redirect.status_code == 302 and redirect.headers["location"] == UPDATED
        else:
            assert redirect.status_code == 404
