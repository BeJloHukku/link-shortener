from fastapi import Request
from starlette.datastructures import (
    Headers,
    MutableHeaders,
)
from starlette.responses import (
    PlainTextResponse,
    Response,
)
from starlette.types import (
    ASGIApp,
    Message,
    Receive,
    Scope,
    Send,
)

from auth.api.errors import (
    ORIGIN_NOT_ALLOWED,
    error_response,
)
from auth.settings import Settings

MAX_BODY_BYTES = 16 * 1024
CORS_METHODS = ("GET", "POST", "OPTIONS")
CORS_HEADERS = ("Content-Type", "Authorization")


class AuthHttpMiddleware:
    """Enforce the browser request contract for the /auth namespace."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not is_auth_path(scope):
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        origin = allowed_origin(scope, headers)
        method = scope["method"]

        async def send_auth_response(message: Message) -> None:
            if message["type"] == "http.response.start":
                add_auth_headers(MutableHeaders(scope=message), origin, method)
            await send(message)

        if method == "OPTIONS":
            await preflight(headers, origin)(scope, receive, send_auth_response)
        elif method == "POST":
            await self.handle_post(scope, receive, send_auth_response, headers, origin)
        else:
            await self.app(scope, receive, send_auth_response)

    async def handle_post(
        self, scope: Scope, receive: Receive, send: Send, headers: Headers, origin: str | None
    ) -> None:
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > MAX_BODY_BYTES:
                response = error_response(413, "request_too_large", "Превышен размер запроса.")
                await response(scope, receive, send)
                return
            body.extend(chunk)
            if not message.get("more_body"):
                break

        if origin is None:
            response = error_response(403, "origin_not_allowed", ORIGIN_NOT_ALLOWED)
        elif (
            headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json"
        ):
            response = error_response(415, "unsupported_media_type", "Ожидается application/json.")
        elif not is_utf8_json_body(body):
            response = error_response(422, "invalid_input", "Неверный формат ввода.")
        else:
            pending = True

            async def receive_buffered() -> Message:
                nonlocal pending
                if pending:
                    pending = False
                    return {"type": "http.request", "body": bytes(body)}
                return await receive()

            await self.app(scope, receive_buffered, send)
            return

        await response(scope, receive, send)


def is_utf8_json_body(body: bytearray) -> bool:
    try:
        decoded = body.decode("utf-8")
    except UnicodeDecodeError:
        return False
    # Prevent the JSON parser from auto-detecting BOM-less UTF-16 or UTF-32.
    return "\x00" not in decoded


def allowed_origin(scope: Scope, headers: Headers) -> str | None:
    settings: Settings = scope["app"].state.settings
    origins = headers.getlist("origin")
    if len(origins) == 1 and origins[0] in settings.allowed_origins:
        return origins[0]
    return None


def add_auth_headers(headers: MutableHeaders, origin: str | None, method: str) -> None:
    headers["Cache-Control"] = "no-store"
    headers.add_vary_header("Origin")
    if origin is not None and method != "OPTIONS":
        headers["Access-Control-Allow-Origin"] = origin
        headers["Access-Control-Allow-Credentials"] = "true"
        headers["Access-Control-Expose-Headers"] = "WWW-Authenticate"


async def handle_unexpected_error(request: Request, _exc: Exception) -> Response:
    if not is_auth_path(request.scope):
        return PlainTextResponse("Internal Server Error", status_code=500)
    response = error_response(500, "internal_error", "Внутренняя ошибка сервиса.")
    add_auth_headers(
        response.headers, allowed_origin(request.scope, request.headers), request.method
    )
    return response


def is_auth_path(scope: Scope) -> bool:
    path = scope["path"]
    root_path = scope.get("root_path", "").rstrip("/")
    if root_path and path.startswith(f"{root_path}/"):
        path = path.removeprefix(root_path)
    return path.startswith("/auth/")


def preflight(headers: Headers, origin: str | None) -> Response:
    vary = {
        "Vary": "Access-Control-Request-Method, Access-Control-Request-Headers, "
        "Access-Control-Request-Private-Network"
    }
    if origin is None:
        return error_response(403, "origin_not_allowed", ORIGIN_NOT_ALLOWED, headers=vary)
    requested_headers = {
        name.strip().lower()
        for value in headers.getlist("access-control-request-headers")
        for name in value.split(",")
    }
    if (
        headers.get("access-control-request-method") not in CORS_METHODS
        or not requested_headers <= {"content-type", "authorization"}
        or "access-control-request-private-network" in headers
    ):
        return error_response(403, "cors_not_allowed", "Запрос CORS не разрешён.", headers=vary)
    return Response(
        status_code=204,
        headers={
            **vary,
            "Access-Control-Allow-Origin": origin,
            "Access-Control-Allow-Credentials": "true",
            "Access-Control-Allow-Methods": ", ".join(CORS_METHODS),
            "Access-Control-Allow-Headers": ", ".join(CORS_HEADERS),
        },
    )
