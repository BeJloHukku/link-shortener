from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from auth.api.schemas import ErrorResponse
from auth.application.exceptions import (
    AuthError,
    EmailTaken,
    InvalidCredentials,
    InvalidInput,
    InvalidToken,
    ServiceUnavailable,
)

ORIGIN_NOT_ALLOWED = "Origin запроса отсутствует или не разрешён."


def error_response(
    status_code: int, code: str, detail: str, *, headers: dict[str, str] | None = None
) -> JSONResponse:
    return JSONResponse(
        ErrorResponse(code=code, detail=detail).model_dump(),
        status_code=status_code,
        headers=headers,
    )


async def handle_auth_error(request: Request, exc: AuthError) -> JSONResponse:
    match exc:
        case InvalidCredentials():
            return error_response(401, "invalid_credentials", "Неверный email или пароль.")
        case InvalidToken():
            headers = (
                {"WWW-Authenticate": "Bearer"}
                if getattr(request.state, "bearer_required", False)
                else None
            )
            return error_response(
                401,
                "invalid_token",
                "Токен отсутствует, недействителен или истёк.",
                headers=headers,
            )
        case EmailTaken():
            return error_response(409, "email_taken", "Этот email уже зарегистрирован.")
        case InvalidInput():
            return error_response(422, "invalid_input", "Неверный формат ввода.")
        case ServiceUnavailable():
            return error_response(503, "service_unavailable", "Сервис временно недоступен.")
        case _:
            raise exc


async def handle_validation_error(_request: Request, _exc: RequestValidationError) -> JSONResponse:
    return error_response(422, "invalid_input", "Неверный формат ввода.")
