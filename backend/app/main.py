"""FastAPI application factory and Uvicorn entry point."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.router import router
from app.auth.service import DeviceAccessDeniedError, InvalidCredentialsError
from app.core.config import Settings
from app.database.connection import create_database
from app.database.init_db import initialize_database
from app.safe_zones.service import DeviceNotFoundError, SafeZoneNotFoundError
from app.services import create_services

_FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"

_ERROR_STATUS = {
    DeviceNotFoundError: 404,
    SafeZoneNotFoundError: 404,
    InvalidCredentialsError: 401,
    DeviceAccessDeniedError: 403,
}


def create_app(settings: Settings | None = None) -> FastAPI:
    """Initialize shared services and create missing S2/S4 tables on startup."""
    config = settings if settings is not None else Settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        engine, sessions = create_database(config.database_url)
        try:
            initialize_database(engine)
            application.state.sessions = sessions
            application.state.settings = config
            application.state.services = create_services(sessions, config)
            yield
        finally:
            engine.dispose()

    application = FastAPI(title=config.app_name, lifespan=lifespan)
    application.include_router(router)

    for exc_type, status_code in _ERROR_STATUS.items():
        application.add_exception_handler(
            exc_type,
            lambda _request, exc, status_code=status_code: JSONResponse(status_code, {"detail": str(exc)}),
        )

    if _FRONTEND_DIR.is_dir():
        application.mount("/", StaticFiles(directory=_FRONTEND_DIR, html=True), name="frontend")

    return application


app = create_app()
