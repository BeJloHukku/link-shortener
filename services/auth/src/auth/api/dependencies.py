import re
from datetime import (
    UTC,
    datetime,
)

from fastapi import (
    Request,
    Response,
)

from auth.application.exceptions import InvalidToken
from auth.infrastructure.db.database import check_database

REFRESH_COOKIE = "refresh_token"
MAX_SESSION_SECONDS = 2592000
BEARER = re.compile(r"Bearer +([A-Za-z0-9._~+/-]+=*)", re.IGNORECASE | re.ASCII)


async def require_ready_database(request: Request) -> None:
    await check_database(request.app.state.db_engine)


def read_bearer(request: Request) -> str:
    request.state.bearer_required = True
    headers = request.headers.getlist("Authorization")
    match = BEARER.fullmatch(headers[0]) if len(headers) == 1 else None
    if match is None:
        raise InvalidToken
    return match[1]


def read_refresh_cookie(request: Request) -> str | None:
    return request.cookies.get(REFRESH_COOKIE)


def set_refresh_cookie(
    response: Response, token: str, *, expires_at: datetime, secure: bool
) -> None:
    remaining = int((expires_at - datetime.now(UTC)).total_seconds())
    response.set_cookie(
        REFRESH_COOKIE,
        value=token,
        max_age=max(0, min(remaining, MAX_SESSION_SECONDS)),
        expires=expires_at.astimezone(UTC),
        path="/auth",
        secure=secure,
        httponly=True,
        samesite="lax",
    )


def clear_refresh_cookie(response: Response, *, secure: bool) -> None:
    set_refresh_cookie(response, "", expires_at=datetime.fromtimestamp(0, UTC), secure=secure)
