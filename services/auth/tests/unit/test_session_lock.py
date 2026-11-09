from datetime import (
    UTC,
    datetime,
    timedelta,
)
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from auth.infrastructure.db.session_lock import lock_session


@pytest.mark.parametrize("exists", [False, True])
async def test_lock_uses_existing_session_and_refreshes_row(exists):
    database_session = AsyncMock(spec=AsyncSession)
    now = datetime.now(UTC)
    row = SimpleNamespace(
        id=uuid4(),
        user_id=uuid4(),
        created_at=now,
        absolute_expires_at=now + timedelta(days=1),
        revoked_at=None,
    )
    database_session.get.return_value = row if exists else None

    locked = await lock_session(database_session, type(row), row.id)

    database_session.get.assert_awaited_once_with(
        type(row), row.id, with_for_update=True, populate_existing=True
    )
    database_session.commit.assert_not_called()
    if exists:
        assert locked.model_dump() == vars(row)
    else:
        assert locked is None
