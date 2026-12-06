import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import (
    AsyncMock,
    Mock,
)

import pytest
from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy.engine import make_url

from shortener.accounts.api import authenticated_user
from shortener.errors import LinkNotFound
from shortener.links.application import (
    CacheInvalidationUnavailable,
    Link,
    Links,
    Redirects,
    RedirectTarget,
    validate_target_url,
)
from shortener.links.infrastructure.cache import (
    CACHE_TTL_SECONDS,
    GENERATION_TTL_SECONDS,
    INVALIDATE,
    PUT_IF_CURRENT,
    RedisRedirectCache,
)
from shortener.main import create_app

INITIAL = "https://example.com/previous"
UPDATED = "https://example.com/updated"
CODE = "edit-link"


@pytest.mark.parametrize("operation", ["change", "delete"])
@pytest.mark.parametrize("redis_fails", [False, True])
def test_mutation_locks_and_invalidates_before_transaction_exit(operation, redis_fails):
    actions = []

    async def lock(code):
        assert code == CODE
        actions.append("lock")

    async def write(owner_id, code, *_args):
        assert (owner_id, code) == (42, CODE)
        actions.append("write")
        return Link(1, CODE, UPDATED)

    async def invalidate(code):
        assert code == CODE
        actions.append("invalidate")
        if redis_fails:
            raise CacheInvalidationUnavailable

    @asynccontextmanager
    async def transaction():
        try:
            yield SimpleNamespace(lock_code=lock, append_version=write, mark_deleted=write)
        except CacheInvalidationUnavailable:
            actions.append("rollback")
            raise
        else:
            actions.append("commit")

    links = Links(transaction, SimpleNamespace(invalidate=invalidate))

    async def mutate():
        if operation == "change":
            assert await links.change_target(42, CODE, UPDATED) == Link(1, CODE, UPDATED)
        else:
            await links.delete(42, CODE)

    if redis_fails:
        with pytest.raises(CacheInvalidationUnavailable):
            asyncio.run(mutate())
    else:
        asyncio.run(mutate())
    assert actions == ["lock", "write", "invalidate", "rollback" if redis_fails else "commit"]


@pytest.mark.parametrize(
    ("cached", "stored"),
    [(RedirectTarget(1, INITIAL), None), (None, RedirectTarget(2, UPDATED)), (None, None)],
)
def test_redirect_only_reads_db_target_on_cache_miss(cached, stored):
    repo = SimpleNamespace(lock_code=AsyncMock(), find_redirect=AsyncMock(return_value=stored))
    cache = SimpleNamespace(get=AsyncMock(return_value=cached), put=AsyncMock())
    locked = False

    @asynccontextmanager
    async def transaction():
        nonlocal locked
        locked = True
        try:
            yield repo
        finally:
            locked = False

    target = cached or stored

    async def publish(event):
        assert not locked
        assert target is not None and event.version_id == target.version_id

    publisher = SimpleNamespace(publish=AsyncMock(side_effect=publish))
    redirects = Redirects(transaction, cache, publisher)

    if target is None:
        with pytest.raises(LinkNotFound):
            asyncio.run(redirects.open(CODE))
        publisher.publish.assert_not_awaited()
    else:
        assert asyncio.run(redirects.open(CODE)) == target.target_url
        publisher.publish.assert_awaited_once()

    repo.lock_code.assert_awaited_once_with(CODE, shared=True)
    if cached is None:
        repo.find_redirect.assert_awaited_once_with(CODE)
    else:
        repo.find_redirect.assert_not_awaited()
    if stored is not None:
        cache.put.assert_awaited_once_with(CODE, stored)
    else:
        cache.put.assert_not_awaited()


def test_redis_fill_uses_observed_generation_and_invalidates_missing_key():
    redis = SimpleNamespace(set=AsyncMock(return_value=b"old-generation"), eval=AsyncMock())
    cache = RedisRedirectCache(redis)
    asyncio.run(cache.put(CODE, RedirectTarget(1, INITIAL)))
    redis.set.assert_awaited_once()
    assert redis.set.call_args.kwargs == {"nx": True, "get": True, "ex": GENERATION_TTL_SECONDS}
    args = redis.eval.call_args.args
    assert args[:5] == (
        PUT_IF_CURRENT,
        2,
        f"redirect:{CODE}",
        f"redirect-generation:{CODE}",
        b"old-generation",
    )
    assert args[-1] == CACHE_TTL_SECONDS

    redis.eval.side_effect = [0, RedisConnectionError("Redis unavailable")]
    asyncio.run(cache.invalidate(CODE))
    args = redis.eval.call_args.args
    assert args[:4] == (INVALIDATE, 2, f"redirect:{CODE}", f"redirect-generation:{CODE}")
    assert args[4] != "old-generation"
    with pytest.raises(CacheInvalidationUnavailable):
        asyncio.run(cache.invalidate(CODE))


def test_patch_rejects_malformed_punycode_before_opening_a_transaction():
    app = create_app(make_url("postgresql+asyncpg://localhost/shortener"))
    app.dependency_overrides[authenticated_user] = lambda: 42
    transaction = Mock()
    with TestClient(app) as client:
        app.state.links = Links(transaction, SimpleNamespace())
        response = client.patch(f"/api/links/{CODE}", json={"target_url": "https://xn--a.com/"})
    assert response.status_code == 400
    transaction.assert_not_called()


@pytest.mark.parametrize("url", ["https://straße.de/", "https://xn--strae-oqa.de/"])
def test_accepts_valid_idna_labels(url):
    validate_target_url(url)


def test_mutation_contract_with_and_without_session():
    app = create_app(make_url("postgresql+asyncpg://localhost/shortener"))
    with TestClient(app) as client:
        path = f"/api/links/{CODE}"
        bad_json = {"headers": {"content-type": "application/json"}, "content": b"{"}
        assert client.patch(path, **bad_json).status_code == 401
        assert client.delete(path).status_code == 401

        app.dependency_overrides[authenticated_user] = lambda: 42
        service = SimpleNamespace(
            change_target=AsyncMock(return_value=Link(1, CODE, UPDATED)),
            delete=AsyncMock(side_effect=[None, CacheInvalidationUnavailable("Redis unavailable")]),
        )
        app.state.links = service

        assert client.patch(path, **bad_json).status_code == 400
        assert client.patch(path, json={"target_url": UPDATED, "owner_id": 7}).status_code == 400
        service.change_target.assert_not_awaited()

        response = client.patch(path, json={"target_url": UPDATED})
        assert response.status_code == 200 and response.json()["short_url"].endswith(f"/{CODE}")
        service.change_target.assert_awaited_once_with(42, CODE, UPDATED)

        response = client.delete(path)
        assert response.status_code == 204 and response.content == b""
        response = client.delete(path)
        assert response.status_code == 503
        assert response.json()["error"] == "cache_invalidation_unavailable"
