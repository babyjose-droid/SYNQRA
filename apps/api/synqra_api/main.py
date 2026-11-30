from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import __version__
from .config import get_settings
from .errors import APIError, api_error_handler
from .routes import auth, chat, health, usage


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="SYNQRA API",
        version=__version__,
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None,
    )
    app.add_exception_handler(APIError, api_error_handler)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type", "X-Workspace-Id"],
    )
    for r in (health.router, auth.router, chat.router, usage.router):
        app.include_router(r)
    return app


app = create_app()
