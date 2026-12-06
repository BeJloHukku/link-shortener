from dataclasses import dataclass
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    Request,
    Response,
)
from fastapi.responses import RedirectResponse
from pydantic import (
    BaseModel,
    ConfigDict,
    ValidationError,
)

from shortener.accounts.api import authenticated_user
from shortener.errors import InvalidInput
from shortener.http_errors import (
    DEFAULT_ERROR,
    error_responses,
)
from shortener.links.application import (
    Link,
    Links,
    Redirects,
)

router = APIRouter(prefix="/api/links", tags=["links"], responses=DEFAULT_ERROR)
public_router = APIRouter(tags=["redirect"], responses=DEFAULT_ERROR)


class TargetBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_url: str


class CreateLinkBody(TargetBody):
    code: str | None = None


@dataclass(frozen=True)
class LinkResponse:
    id: int
    code: str
    short_url: str
    target_url: str


def link_service(request: Request) -> Links:
    return request.app.state.links


def link_response(link: Link, request: Request) -> LinkResponse:
    return LinkResponse(
        link.id, link.code, f"{request.app.state.public_base_url}/{link.code}", link.target_url
    )


LinkService = Annotated[Links, Depends(link_service)]
Owner = Annotated[int, Depends(authenticated_user)]


def json_body_schema(model: type[BaseModel]) -> dict:
    return {
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": model.model_json_schema()}},
        }
    }


async def read_json_body[Body: BaseModel](request: Request, model: type[Body]) -> Body:
    media_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if media_type != "application/json":
        raise InvalidInput("Expected a JSON request body.")
    try:
        return model.model_validate_json(await request.body())
    except ValidationError as error:
        raise InvalidInput("Invalid request data.") from error


@router.post(
    "",
    status_code=201,
    responses=error_responses(400, 401, 409, 503),
    openapi_extra=json_body_schema(CreateLinkBody),
)
async def create_link(owner: Owner, links: LinkService, request: Request) -> LinkResponse:
    # FastAPI resolves the owner dependency before the handler reads the body.
    body = await read_json_body(request, CreateLinkBody)
    link = await links.create(owner, body.target_url, body.code)
    return link_response(link, request)


@router.get("", responses=error_responses(401))
async def list_links(
    owner: Owner, links: LinkService, request: Request, response: Response
) -> list[LinkResponse]:
    response.headers["Cache-Control"] = "no-store"
    return [link_response(link, request) for link in await links.list_active(owner)]


@router.patch(
    "/{code}",
    responses=error_responses(400, 401, 404, 503),
    openapi_extra=json_body_schema(TargetBody),
)
async def change_link(
    code: str, owner: Owner, links: LinkService, request: Request
) -> LinkResponse:
    body = await read_json_body(request, TargetBody)
    link = await links.change_target(owner, code, body.target_url)
    return link_response(link, request)


@router.delete(
    "/{code}",
    status_code=204,
    response_class=Response,
    responses=error_responses(401, 404, 503),
)
async def delete_link(code: str, owner: Owner, links: LinkService) -> Response:
    await links.delete(owner, code)
    return Response(status_code=204)


@public_router.get(
    "/{code}",
    status_code=302,
    response_class=RedirectResponse,
    responses={
        **error_responses(404, 503),
        302: {"headers": {"Location": {"schema": {"type": "string"}}}},
    },
)
async def redirect(code: str, request: Request) -> RedirectResponse:
    redirects: Redirects = request.app.state.redirects
    target_url = await redirects.open(code)
    return RedirectResponse(target_url, status_code=302, headers={"Cache-Control": "no-store"})
