from typing import Annotated

from fastapi import (
    APIRouter,
    Cookie,
    Depends,
    Request,
    Response,
)
from pydantic import (
    BaseModel,
    ConfigDict,
)

from shortener.accounts.application import (
    SESSION_TTL,
    Account,
    Accounts,
)
from shortener.http_errors import (
    DEFAULT_ERROR,
    error_responses,
)

router = APIRouter(prefix="/api/auth", tags=["accounts"], responses=DEFAULT_ERROR)


class CredentialsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    login: str
    password: str


def account_service(request: Request) -> Accounts:
    return request.app.state.accounts


AccountService = Annotated[Accounts, Depends(account_service)]


async def authenticated_user(
    accounts: AccountService, session_id: Annotated[str | None, Cookie()] = None
) -> int:
    return await accounts.authenticated_user(session_id)


@router.post("/register", status_code=201, responses=error_responses(400, 409))
async def register(body: CredentialsBody, accounts: AccountService) -> Account:
    return await accounts.register(body.login, body.password)


@router.post("/login", responses=error_responses(400, 401))
async def login(
    body: CredentialsBody, accounts: AccountService, request: Request, response: Response
) -> Account:
    account, token = await accounts.login(body.login, body.password)
    response.set_cookie(
        "session_id",
        token,
        max_age=int(SESSION_TTL.total_seconds()),
        path="/api",
        httponly=True,
        secure=request.app.state.secure_cookies,
        samesite="lax",
    )
    response.headers["Cache-Control"] = "no-store"
    return account
