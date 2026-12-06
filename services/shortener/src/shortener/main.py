import os
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import (
    async_sessionmaker,
    create_async_engine,
)

from shortener.accounts.api import router as accounts_router
from shortener.accounts.application import (
    Accounts,
    LoginTaken,
)
from shortener.accounts.infrastructure.passwords import Argon2Passwords
from shortener.accounts.infrastructure.repository import SqlAccounts
from shortener.errors import LinkNotFound
from shortener.http_errors import configure_errors
from shortener.infrastructure.database import database_url
from shortener.infrastructure.rabbitmq import rabbitmq_url
from shortener.links.api import public_router
from shortener.links.api import router as links_router
from shortener.links.application import (
    CacheInvalidationUnavailable,
    CodeGenerationExhausted,
    CodeTaken,
    Links,
    PublicationUnavailable,
    Redirects,
)
from shortener.links.infrastructure.cache import RedisRedirectCache
from shortener.links.infrastructure.publisher import RabbitClickPublisher
from shortener.links.infrastructure.repository import SqlLinks
from shortener.statistics.api import router as statistics_router
from shortener.statistics.application import Statistics
from shortener.statistics.infrastructure.repository import SqlStatistics

WEB_DIR = Path(__file__).with_name("web")


def create_app(database: URL | None = None, public_base_url: str | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI):
        origin = (
            public_base_url or os.environ.get("PUBLIC_BASE_URL", "http://localhost:8000")
        ).rstrip("/")
        engine = create_async_engine(
            database or database_url(),
            hide_parameters=True,
            pool_pre_ping=True,
            isolation_level="READ COMMITTED",
        )
        try:
            sessions = async_sessionmaker(engine)

            @asynccontextmanager
            async def account_transaction():
                async with sessions.begin() as session:
                    yield SqlAccounts(session)

            @asynccontextmanager
            async def link_transaction():
                async with sessions.begin() as session:
                    yield SqlLinks(session)

            @asynccontextmanager
            async def statistics_transaction():
                async with sessions.begin() as session:
                    yield SqlStatistics(session)

            application.state.accounts = Accounts(account_transaction, Argon2Passwords())
            application.state.public_base_url = origin
            application.state.secure_cookies = urlsplit(origin).scheme == "https"
            application.state.statistics = Statistics(statistics_transaction)
            publisher = RabbitClickPublisher(rabbitmq_url())
            async with Redis.from_url(
                os.environ.get("REDIS_URL", "redis://localhost:6379/0"),
                socket_connect_timeout=0.15,
                socket_timeout=0.15,
                retry=Retry(NoBackoff(), 0),
            ) as redis:
                cache = RedisRedirectCache(redis)
                application.state.links = Links(link_transaction, cache)
                application.state.redirects = Redirects(link_transaction, cache, publisher)
                try:
                    yield
                finally:
                    await publisher.close()
        finally:
            await engine.dispose()

    application = FastAPI(
        title="Link Shortener",
        docs_url="/internal/docs",
        redoc_url=None,
        openapi_url="/internal/openapi.json",
        swagger_ui_oauth2_redirect_url=None,
        lifespan=lifespan,
    )

    @application.get("/", include_in_schema=False)
    def cabinet_page() -> FileResponse:
        return FileResponse(WEB_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    @application.get("/internal/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    application.mount("/internal/web", StaticFiles(directory=WEB_DIR), name="cabinet-assets")
    application.include_router(accounts_router)
    application.include_router(links_router)
    application.include_router(statistics_router)
    application.include_router(public_router)
    configure_errors(
        application,
        {
            LoginTaken: (409, "login_taken"),
            CodeTaken: (409, "code_taken"),
            CodeGenerationExhausted: (503, "code_generation_exhausted"),
            LinkNotFound: (404, "link_not_found"),
            CacheInvalidationUnavailable: (503, "cache_invalidation_unavailable"),
            PublicationUnavailable: (503, "publication_unavailable"),
        },
    )
    return application


app = create_app()
