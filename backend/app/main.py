from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import Settings, get_settings
from app.core.errors import (
    AppError,
    app_error_handler,
    http_exception_handler,
    validation_exception_handler,
)
from app.core.ratelimit import RateLimiter
from app.core.request_info import (
    origin_check_middleware,
    request_context_middleware,
    security_headers_middleware,
)
from app.db.database import Database
from app.db.migrate import run_migrations
from app.routers import admin as admin_router
from app.routers import auth as auth_router
from app.routers import characters as characters_router
from app.routers import chat as chat_router
from app.routers import config as config_router
from app.routers import economy as economy_router
from app.routers import engagement as engagement_router
from app.routers import health as health_router
from app.routers import oauth as oauth_router
from app.routers import users as users_router
from app.services.characters_seed import seed_characters
from app.services.config import seed_default_config
from app.services.engagement_seed import seed_engagement
from app.services.products_seed import seed_products


def configure_logging(settings: Settings) -> None:
    level = logging.DEBUG if settings.debug else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("aiosqlite").setLevel(logging.WARNING)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings.resolved_data_dir.mkdir(parents=True, exist_ok=True)
        settings.resolved_uploads_dir.mkdir(parents=True, exist_ok=True)
        settings.resolved_requests_dir.mkdir(parents=True, exist_ok=True)

        await run_migrations(settings)
        database = Database(settings)
        app.state.database = database
        app.state.rate_limiter = RateLimiter()

        async with database.session_factory() as session:
            await seed_default_config(session)
            await session.commit()
            await seed_characters(session, settings)
            await seed_products(session)
            await seed_engagement(session)

        try:
            yield
        finally:
            await database.dispose()

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        docs_url="/api/docs" if settings.debug else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if settings.debug else None,
        lifespan=lifespan,
    )
    app.state.settings = settings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_origin_regex=settings.cors_origin_regex,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-Id"],
    )
    app.middleware("http")(origin_check_middleware)
    app.middleware("http")(request_context_middleware)
    app.middleware("http")(security_headers_middleware)

    app.add_exception_handler(AppError, app_error_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_request, exc: Exception):
        logging.getLogger("joiara.error").exception("unhandled_error: %s", exc)
        from app.core.errors import error_response

        return error_response(500, "internal_error", "Internal server error")

    prefix = "/api/v1"
    app.include_router(health_router.router, prefix=prefix)
    app.include_router(config_router.router, prefix=prefix)
    app.include_router(auth_router.router, prefix=prefix)
    app.include_router(oauth_router.router, prefix=prefix)
    app.include_router(users_router.router, prefix=prefix)
    app.include_router(characters_router.router_public, prefix=prefix)
    app.include_router(characters_router.router_characters, prefix=prefix)
    app.include_router(characters_router.router_me, prefix=prefix)
    app.include_router(characters_router.router_reports, prefix=prefix)
    app.include_router(chat_router.router, prefix=prefix)
    app.include_router(economy_router.router, prefix=prefix)
    app.include_router(economy_router.webhook_router, prefix=prefix)
    app.include_router(engagement_router.router, prefix=prefix)
    app.include_router(admin_router.router, prefix=prefix)

    # Static uploads (created during lifespan; check_dir=False avoids import-time IO).
    settings.resolved_uploads_dir.mkdir(parents=True, exist_ok=True)
    app.mount(
        "/uploads",
        StaticFiles(directory=str(settings.resolved_uploads_dir), check_dir=False),
        name="uploads",
    )

    return app


app = create_app()
