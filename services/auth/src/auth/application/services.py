from uuid import UUID

from auth.application.dto import UserDTO
from auth.application.exceptions import InvalidToken
from auth.application.ports import UnitOfWorkFactory


async def get_active_user(user_id: UUID, transactions: UnitOfWorkFactory) -> UserDTO:
    """Look up the current public profile after the caller has verified the access token."""
    async with transactions() as transaction:
        user = await transaction.users.get_by_id(user_id)
        if user is None or not user.is_active:
            raise InvalidToken
        return UserDTO(id=user.id, email=user.email, created_at=user.created_at)
