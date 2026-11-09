from fastapi import (
    APIRouter,
    Depends,
)

from auth.api.dependencies import require_ready_database

router = APIRouter(tags=["health"])


@router.get("/health/live")
async def liveness() -> dict[str, str]:
    return {"status": "ok"}


@router.get(
    "/health/ready",
    dependencies=[Depends(require_ready_database)],
    responses={503: {"description": "Database unavailable"}},
)
async def readiness() -> dict[str, str]:
    return {"status": "ok"}
