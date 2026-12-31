import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI, Request, Response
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

_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


def _error_handler(status_code: int) -> Callable[[Request, Exception], JSONResponse]:
    def handle(_request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=status_code, content={"detail": str(exc)})

    return handle


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings if settings is not None else Settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        engine, sessions = create_database(config.database_url)
        monitor_task: asyncio.Task[None] | None = None
        try:
            initialize_database(engine)
            application.state.sessions = sessions
            application.state.settings = config
            services = create_services(sessions, config)
            application.state.services = services
            monitor_task = asyncio.create_task(services.safety.run_forever())
            yield
        finally:
            if monitor_task is not None:
                monitor_task.cancel()
                with suppress(asyncio.CancelledError):
                    await monitor_task
            engine.dispose()

    application = FastAPI(title=config.app_name, lifespan=lifespan)
    application.include_router(router)

    for exc_type, status_code in _ERROR_STATUS.items():
        application.add_exception_handler(exc_type, _error_handler(status_code))

    @application.middleware("http")
    async def add_security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        for header, value in _SECURITY_HEADERS.items():
            response.headers.setdefault(header, value)
        cache_policy = "no-store" if request.url.path.startswith("/api/") else "no-cache"
        response.headers.setdefault("Cache-Control", cache_policy)
        return response

    if _FRONTEND_DIR.is_dir():
        application.mount("/", StaticFiles(directory=_FRONTEND_DIR, html=True), name="frontend")

    return application


app = create_app()
