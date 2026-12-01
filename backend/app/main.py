"""FastAPI application factory and Uvicorn entry point."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.router import router
from app.core.config import Settings
from app.database.connection import create_database
from app.database.init_db import initialize_database
from app.services import create_services


def create_app(settings: Settings | None = None) -> FastAPI:
    """Initialize shared services and create missing S2 tables on startup."""
    config = settings if settings is not None else Settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        engine, sessions = create_database(config.database_url)
        try:
            initialize_database(engine)
            application.state.sessions = sessions
            application.state.services = create_services(sessions, config)
            yield
        finally:
            engine.dispose()

    application = FastAPI(title=config.app_name, lifespan=lifespan)
    application.include_router(router)
    return application


app = create_app()
