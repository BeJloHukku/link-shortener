import json
import logging
from dataclasses import asdict
from uuid import uuid4

from redis.asyncio import Redis
from redis.exceptions import RedisError

from shortener.errors import InvalidInput
from shortener.links.application import (
    CacheInvalidationUnavailable,
    RedirectTarget,
    validate_target_url,
)

CACHE_TTL_SECONDS = 300
GENERATION_TTL_SECONDS = 2 * CACHE_TTL_SECONDS

PUT_IF_CURRENT = """
if redis.call("GET", KEYS[2]) == ARGV[1] then
    return redis.call("SET", KEYS[1], ARGV[2], "EX", ARGV[3])
end
return nil
"""
INVALIDATE = """
redis.call("SET", KEYS[2], ARGV[1], "EX", ARGV[2])
return redis.call("DEL", KEYS[1])
"""
logger = logging.getLogger(__name__)


class RedisRedirectCache:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def get(self, code: str) -> RedirectTarget | None:
        try:
            value = await self._redis.get(f"redirect:{code}")
        except RedisError:
            logger.warning("Redis unavailable during redirect lookup")
            return None

        if value is None:
            return None
        try:
            data = json.loads(value)
            version_id, target_url = data["version_id"], data["target_url"]
            if (
                not isinstance(version_id, int)
                or isinstance(version_id, bool)
                or not 1 <= version_id <= 2**63 - 1
                or not isinstance(target_url, str)
            ):
                raise ValueError("Invalid cached target")
            validate_target_url(target_url)
        except ValueError, KeyError, TypeError, InvalidInput:
            logger.warning("Ignoring an invalid cached redirect target")
            return None
        return RedirectTarget(version_id, target_url)

    async def put(self, code: str, target: RedirectTarget) -> None:
        token = uuid4().hex
        generation_key = f"redirect-generation:{code}"
        try:
            # SET NX GET returns the existing token, or nil if this was the
            # first fill. A delayed write must still match that exact token.
            previous = await self._redis.set(
                generation_key, token, ex=GENERATION_TTL_SECONDS, nx=True, get=True
            )
            await self._redis.eval(
                PUT_IF_CURRENT,
                2,
                f"redirect:{code}",
                generation_key,
                previous if previous is not None else token,
                json.dumps(asdict(target)),
                CACHE_TTL_SECONDS,
            )
        except RedisError:
            logger.warning("Redis unavailable during redirect cache fill")

    async def invalidate(self, code: str) -> None:
        try:
            await self._redis.eval(
                INVALIDATE,
                2,
                f"redirect:{code}",
                f"redirect-generation:{code}",
                uuid4().hex,
                GENERATION_TTL_SECONDS,
            )
        except RedisError as error:
            raise CacheInvalidationUnavailable(
                "Could not invalidate the redirect cache."
            ) from error
