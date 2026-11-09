from datetime import (
    UTC,
    datetime,
)
from unittest.mock import (
    AsyncMock,
    Mock,
)
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
)

from auth.application.dto import UserCredentialsDTO
from auth.application.exceptions import InvalidToken
from auth.application.services import get_active_user
from auth.infrastructure.db.transaction import create_transaction_factory


@pytest.fixture
def transaction_dependencies():
    session_factory = async_sessionmaker(class_=AsyncSession)
    user_repository = Mock(get_by_id=AsyncMock())
    users = Mock(return_value=user_repository)
    sessions = Mock()
    return create_transaction_factory(session_factory, users, sessions), users, sessions


@pytest.mark.parametrize("commit", [False, True])
async def test_uow_uses_one_session_and_closes_uncommitted_transaction(
    transaction_dependencies, commit
):
    transactions, users, sessions = transaction_dependencies
    async with transactions() as transaction:
        session = users.call_args.args[0]
        assert session is sessions.call_args.args[0]
        started = await session.begin()
        assert started.is_active
        if commit:
            await transaction.commit()
            assert not started.is_active
    assert not session.in_transaction()

    async with transactions():
        assert users.call_args.args[0] is not session


@pytest.mark.parametrize("is_active", [True, False, None])
async def test_profile_service_returns_only_public_data(transaction_dependencies, is_active):
    transactions, users, _ = transaction_dependencies
    user_id = uuid4()
    user = UserCredentialsDTO(
        id=user_id,
        email="user@example.com",
        created_at=datetime.now(UTC),
        password_hash="private hash",
        is_active=bool(is_active),
    )
    repository = users.return_value
    repository.get_by_id.return_value = None if is_active is None else user

    if is_active:
        profile = await get_active_user(user_id, transactions)
        assert profile.model_dump() == {
            "id": user_id,
            "email": user.email,
            "created_at": user.created_at,
        }
    else:
        with pytest.raises(InvalidToken):
            await get_active_user(user_id, transactions)
    repository.get_by_id.assert_awaited_once_with(user_id)
