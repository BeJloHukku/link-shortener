from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from auth.application.dto import SessionDTO


async def lock_session(
    database_session: AsyncSession, session_model: type, session_id: UUID
) -> SessionDTO | None:
    """Read and lock a session row in the caller's transaction."""
    row = await database_session.get(
        session_model, session_id, with_for_update=True, populate_existing=True
    )
    if row is None:
        return None
    return SessionDTO.model_validate(row, from_attributes=True)
