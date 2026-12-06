from http import HTTPStatus

from fastapi import (
    FastAPI,
    Request,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException

from shortener.errors import (
    InvalidInput,
    Unauthorized,
)


class ErrorBody(BaseModel):
    error: str
    message: str


DEFAULT_ERROR = {"default": {"model": ErrorBody}}


def error_responses(*statuses: int) -> dict:
    return {status: {"model": ErrorBody} for status in statuses}


def error_response(
    status: int, code: str, message: str, headers: dict[str, str] | None = None
) -> JSONResponse:
    return JSONResponse(
        {"error": code, "message": message},
        status_code=status,
        headers={"Cache-Control": "no-store", **(headers or {})},
    )


async def validation_error(_request: Request, _error: RequestValidationError) -> JSONResponse:
    return error_response(400, "invalid_input", "Invalid request data.")


async def http_error(_request: Request, error: HTTPException) -> JSONResponse:
    if error.status_code == 400:
        return error_response(400, "invalid_input", "Invalid request data.", error.headers)
    return error_response(error.status_code, "http_error", str(error.detail), error.headers)


async def unexpected_error(_request: Request, _error: Exception) -> JSONResponse:
    return error_response(500, "internal_error", HTTPStatus.INTERNAL_SERVER_ERROR.phrase)


def configure_errors(app: FastAPI, feature_errors: dict[type[Exception], tuple[int, str]]) -> None:
    responses = {InvalidInput: (400, "invalid_input"), Unauthorized: (401, "unauthorized")}
    responses.update(feature_errors)

    async def application_error(_request: Request, error: Exception) -> JSONResponse:
        status, code = responses[type(error)]
        return error_response(status, code, str(error))

    for error_type in responses:
        app.add_exception_handler(error_type, application_error)
    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_exception_handler(HTTPException, http_error)
    app.add_exception_handler(Exception, unexpected_error)
