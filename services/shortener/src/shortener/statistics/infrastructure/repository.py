from sqlalchemy import (
    select,
    update,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from shortener.events import ClickEvent
from shortener.links.infrastructure.models import (
    LinkRow,
    LinkVersionRow,
)
from shortener.statistics.application import (
    UnknownVersion,
    VersionStatistics,
)
from shortener.statistics.infrastructure.models import ClickEventRow


class SqlStatistics:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_versions(self, owner_id: int, code: str) -> list[VersionStatistics]:
        query = (
            select(LinkVersionRow.version_id, LinkVersionRow.target_url, LinkVersionRow.click_count)
            .join(LinkRow, LinkRow.link_id == LinkVersionRow.link_id)
            .where(LinkRow.owner_id == owner_id, LinkRow.code == code, LinkRow.deleted_at.is_(None))
            .order_by(LinkVersionRow.version_no)
        )
        return [VersionStatistics(*row) for row in await self._session.execute(query)]

    async def record(self, event: ClickEvent) -> None:
        add_event = (
            insert(ClickEventRow)
            .values(
                event_id=event.event_id,
                version_id=event.version_id,
                occurred_at=event.occurred_at,
            )
            .on_conflict_do_nothing(index_elements=[ClickEventRow.event_id])
            .returning(ClickEventRow.event_id)
        )
        try:
            inserted = await self._session.scalar(add_event)
        except IntegrityError as error:
            if getattr(error.orig, "sqlstate", None) == "23503":
                raise UnknownVersion("Target version does not exist.") from error
            raise
        if inserted is not None:
            await self._session.execute(
                update(LinkVersionRow)
                .where(LinkVersionRow.version_id == event.version_id)
                .values(click_count=LinkVersionRow.click_count + 1)
            )
