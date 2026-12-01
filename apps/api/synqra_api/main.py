from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import (
    __version__,
    handlers,  # noqa: F401  (register job handlers)
)
from .config import get_settings
from .errors import APIError, api_error_handler
from .observability import RequestContextMiddleware, configure_logging
from .routes import (
    admin,
    auth,
    billing,
    chat,
    connectors,
    files,
    health,
    integrations,
    onboarding,
    studio,
    tasks,
    usage,
    workspaces,
)


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging("api")
    app = FastAPI(
        title="SYNQRA API",
        version=__version__,
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None,
    )
    app.add_exception_handler(APIError, api_error_handler)
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Workspace-Id", "Idempotency-Key", "X-Request-Id"],
        expose_headers=["X-Request-Id"],
    )
    for r in (
        health.router,
        auth.router,
        chat.router,
        usage.router,
        files.router,
        tasks.router,
        studio.router,
        billing.router,
        workspaces.router,
        admin.router,
        integrations.router,
        connectors.router,
        onboarding.router,
    ):
        app.include_router(r)
    return app


app = create_app()
