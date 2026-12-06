from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    Request,
    Response,
)

from shortener.accounts.api import authenticated_user
from shortener.http_errors import (
    DEFAULT_ERROR,
    error_responses,
)
from shortener.statistics.application import (
    LinkStatistics,
    Statistics,
)

router = APIRouter(prefix="/api/links", tags=["statistics"], responses=DEFAULT_ERROR)


@router.get("/{code}/stats", responses=error_responses(401, 404))
async def link_statistics(
    code: str,
    owner: Annotated[int, Depends(authenticated_user)],
    request: Request,
    response: Response,
) -> LinkStatistics:
    response.headers["Cache-Control"] = "no-store"
    statistics: Statistics = request.app.state.statistics
    return await statistics.for_owner(owner, code)
