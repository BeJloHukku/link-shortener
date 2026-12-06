from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from typing import Protocol

from shortener.errors import LinkNotFound
from shortener.events import ClickEvent
from shortener.links.application import valid_code


class UnknownVersion(Exception):
    pass


@dataclass(frozen=True)
class VersionStatistics:
    version_id: int
    target_url: str
    click_count: int


@dataclass(frozen=True)
class LinkStatistics:
    code: str
    versions: list[VersionStatistics]


class StatisticsRepository(Protocol):
    async def list_versions(self, owner_id: int, code: str) -> list[VersionStatistics]: ...

    async def record(self, event: ClickEvent) -> None: ...


class Statistics:
    def __init__(
        self,
        transaction: Callable[[], AbstractAsyncContextManager[StatisticsRepository]],
    ) -> None:
        self._transaction = transaction

    async def for_owner(self, owner_id: int, code: str) -> LinkStatistics:
        if not valid_code(code):
            raise LinkNotFound("Active link not found.")
        async with self._transaction() as repository:
            versions = await repository.list_versions(owner_id, code)
        if not versions:
            raise LinkNotFound("Active link not found.")
        return LinkStatistics(code, versions)

    async def record_click(self, event: ClickEvent) -> None:
        async with self._transaction() as repository:
            await repository.record(event)
