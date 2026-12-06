from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import (
    UTC,
    datetime,
)
from ipaddress import ip_address
from re import (
    fullmatch,
    search,
)
from secrets import token_urlsafe
from typing import Protocol
from urllib.parse import urlsplit
from uuid import uuid4

import idna

from shortener.errors import (
    InvalidInput,
    LinkNotFound,
)
from shortener.events import ClickEvent

CODE_ATTEMPTS = 5


class PublicationUnavailable(Exception):
    pass


class CacheInvalidationUnavailable(Exception):
    pass


class CodeTaken(Exception):
    pass


class CodeGenerationExhausted(Exception):
    pass


@dataclass(frozen=True)
class Link:
    id: int
    code: str
    target_url: str


@dataclass(frozen=True)
class RedirectTarget:
    version_id: int
    target_url: str


class RedirectCache(Protocol):
    async def get(self, code: str) -> RedirectTarget | None: ...

    async def put(self, code: str, target: RedirectTarget) -> None: ...

    async def invalidate(self, code: str) -> None: ...


class ClickPublisher(Protocol):
    async def publish(self, event: ClickEvent) -> None: ...


class LinkRepository(Protocol):
    async def lock_code(self, code: str, *, shared: bool = False) -> None: ...

    async def add_with_initial_version(self, owner_id: int, code: str, target_url: str) -> Link: ...

    async def list_active(self, owner_id: int) -> list[Link]: ...

    async def find_redirect(self, code: str) -> RedirectTarget | None: ...

    async def append_version(self, owner_id: int, code: str, target_url: str) -> Link | None: ...

    async def mark_deleted(self, owner_id: int, code: str) -> bool: ...


def valid_code(code: str) -> bool:
    return fullmatch(r"[A-Za-z0-9_-]{1,64}", code) is not None


def valid_hostname(host: str) -> bool:
    host = host.removesuffix(".")
    try:
        ip_address(host)
    except ValueError:
        labels = idna.encode(host, uts46=True).decode("ascii").split(".")
        # Browsers interpret a numeric final label as an IPv4 address.
        if fullmatch(r"[0-9]+|0x[0-9a-f]*", labels[-1]):
            return False
        return all(fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in labels)
    return True


def validate_target_url(target_url: str) -> None:
    message = "Target URL must be an absolute HTTP or HTTPS URL up to 2000 characters."
    if (
        not 1 <= len(target_url) <= 2000
        or any(char.isspace() or not char.isprintable() or char == "\\" for char in target_url)
        or search(r"%(?![0-9a-fA-F]{2})", target_url)
    ):
        raise InvalidInput(message)

    try:
        url = urlsplit(target_url)
        valid = (
            url.scheme in {"http", "https"}
            and url.hostname is not None
            and url.username is None
            and url.port != 0
            and "%" not in url.netloc
            and valid_hostname(url.hostname)
        )
    except ValueError:
        valid = False
    if not valid:
        raise InvalidInput(message)


class Links:
    def __init__(
        self,
        transaction: Callable[[], AbstractAsyncContextManager[LinkRepository]],
        cache: RedirectCache,
    ) -> None:
        self._transaction = transaction
        self._cache = cache

    async def create(self, owner_id: int, target_url: str, code: str | None) -> Link:
        validate_target_url(target_url)
        if code is not None:
            if not valid_code(code):
                raise InvalidInput(
                    "Code must contain 1–64 ASCII letters, digits, hyphens or underscores."
                )
            async with self._transaction() as links:
                return await links.add_with_initial_version(owner_id, code, target_url)

        for _ in range(CODE_ATTEMPTS):
            try:
                async with self._transaction() as links:
                    return await links.add_with_initial_version(
                        owner_id, token_urlsafe(6), target_url
                    )
            except CodeTaken:
                continue
        raise CodeGenerationExhausted("A short code could not be allocated. Try again.")

    async def list_active(self, owner_id: int) -> list[Link]:
        async with self._transaction() as links:
            return await links.list_active(owner_id)

    async def change_target(self, owner_id: int, code: str, target_url: str) -> Link:
        validate_target_url(target_url)
        if not valid_code(code):
            raise LinkNotFound("Active link not found.")
        async with self._transaction() as links:
            await links.lock_code(code)
            link = await links.append_version(owner_id, code, target_url)
            if link is None:
                raise LinkNotFound("Active link not found.")
            await self._cache.invalidate(code)
        return link

    async def delete(self, owner_id: int, code: str) -> None:
        if not valid_code(code):
            raise LinkNotFound("Active link not found.")
        async with self._transaction() as links:
            await links.lock_code(code)
            if not await links.mark_deleted(owner_id, code):
                raise LinkNotFound("Active link not found.")
            await self._cache.invalidate(code)


class Redirects:
    def __init__(
        self,
        transaction: Callable[[], AbstractAsyncContextManager[LinkRepository]],
        cache: RedirectCache,
        publisher: ClickPublisher,
    ) -> None:
        self._transaction = transaction
        self._cache = cache
        self._publisher = publisher

    async def open(self, code: str) -> str:
        if not valid_code(code):
            raise LinkNotFound("Active link not found.")

        async with self._transaction() as links:
            await links.lock_code(code, shared=True)
            target = await self._cache.get(code)
            if target is None:
                target = await links.find_redirect(code)
                if target is None:
                    raise LinkNotFound("Active link not found.")
                await self._cache.put(code, target)

        await self._publisher.publish(ClickEvent(uuid4(), target.version_id, datetime.now(UTC)))
        return target.target_url
