from datetime import (
    UTC,
    datetime,
)

from sqlalchemy import (
    func,
    select,
    true,
    update,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from shortener.links.application import (
    CodeTaken,
    Link,
    RedirectTarget,
)
from shortener.links.infrastructure.models import (
    LinkRow,
    LinkVersionRow,
)


def current_version():
    return (
        select(LinkVersionRow.version_id, LinkVersionRow.target_url)
        .where(LinkVersionRow.link_id == LinkRow.link_id)
        .order_by(LinkVersionRow.version_no.desc())
        .limit(1)
        .lateral()
    )


def owned_active_link(owner_id: int, code: str):
    return LinkRow.owner_id == owner_id, LinkRow.code == code, LinkRow.deleted_at.is_(None)


class SqlLinks:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def lock_code(self, code: str, *, shared: bool = False) -> None:
        lock_key = func.hashtextextended(f"shortener:link:{code}", 0)
        lock = func.pg_advisory_xact_lock_shared if shared else func.pg_advisory_xact_lock
        await self._session.execute(select(lock(lock_key)))

    async def add_with_initial_version(self, owner_id: int, code: str, target_url: str) -> Link:
        now = datetime.now(UTC)
        query = (
            insert(LinkRow)
            .values(owner_id=owner_id, code=code, created_at=now)
            .on_conflict_do_nothing(constraint="uq_links_code")
            .returning(LinkRow.link_id)
        )
        link_id = await self._session.scalar(query)
        if link_id is None:
            raise CodeTaken("This short code is already in use.")

        self._session.add(
            LinkVersionRow(link_id=link_id, version_no=1, target_url=target_url, created_at=now)
        )
        return Link(link_id, code, target_url)

    async def list_active(self, owner_id: int) -> list[Link]:
        current = current_version()
        query = (
            select(LinkRow.link_id, LinkRow.code, current.c.target_url)
            .join(current, true())
            .where(LinkRow.owner_id == owner_id, LinkRow.deleted_at.is_(None))
            .order_by(LinkRow.link_id)
        )
        return [
            Link(link_id, code, url) for link_id, code, url in await self._session.execute(query)
        ]

    async def find_redirect(self, code: str) -> RedirectTarget | None:
        current = current_version()
        query = (
            select(current.c.version_id, current.c.target_url)
            .select_from(LinkRow)
            .join(current, true())
            .where(LinkRow.code == code, LinkRow.deleted_at.is_(None))
        )
        row = (await self._session.execute(query)).one_or_none()
        return RedirectTarget(*row) if row is not None else None

    async def append_version(self, owner_id: int, code: str, target_url: str) -> Link | None:
        link_id = await self._session.scalar(
            select(LinkRow.link_id).where(*owned_active_link(owner_id, code))
        )
        if link_id is None:
            return None

        latest = await self._session.scalar(
            select(func.max(LinkVersionRow.version_no)).where(LinkVersionRow.link_id == link_id)
        )
        self._session.add(
            LinkVersionRow(
                link_id=link_id,
                version_no=(latest or 0) + 1,
                target_url=target_url,
                created_at=datetime.now(UTC),
            )
        )
        await self._session.flush()
        return Link(link_id, code, target_url)

    async def mark_deleted(self, owner_id: int, code: str) -> bool:
        query = (
            update(LinkRow)
            .where(*owned_active_link(owner_id, code))
            .values(deleted_at=datetime.now(UTC))
            .returning(LinkRow.link_id)
        )
        return await self._session.scalar(query) is not None
