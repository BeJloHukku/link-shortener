from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError

from auth.api.errors import (
    handle_auth_error,
    handle_validation_error,
)
from auth.api.middleware import (
    AuthHttpMiddleware,
    handle_unexpected_error,
)
from auth.api.routes import router
from auth.application.exceptions import AuthError
from auth.infrastructure.db.database import create_engine
from auth.settings import Settings


def create_app(settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI):
        config = settings or Settings.from_env()
        engine = (
            create_engine(config.database_url.get_secret_value()) if config.database_url else None
        )
        application.state.settings = config
        application.state.db_engine = engine
        try:
            yield
        finally:
            if engine is not None:
                await engine.dispose()

    application = FastAPI(title="Link Shortener Auth", lifespan=lifespan)
    application.add_middleware(AuthHttpMiddleware)
    application.add_exception_handler(Exception, handle_unexpected_error)
    application.add_exception_handler(AuthError, handle_auth_error)
    application.add_exception_handler(RequestValidationError, handle_validation_error)
    application.include_router(router)
    return application


app = create_app()
