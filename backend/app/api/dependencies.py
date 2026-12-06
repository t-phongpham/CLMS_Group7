"""FastAPI dependencies to be reused by S4 routers."""

from collections.abc import Iterator

from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.auth.security import InvalidTokenError, decode_access_token
from app.auth.service import DeviceAccessDeniedError
from app.core.config import Settings
from app.services import BackendServices

_bearer_scheme = HTTPBearer()


def get_db(request: Request) -> Iterator[Session]:
    """Provide a request-scoped session. Callers own explicit write transactions."""
    with request.app.state.sessions() as session:
        yield session


def get_services(request: Request) -> BackendServices:
    """Return the application's shared domain services."""
    return request.app.state.services


def get_settings(request: Request) -> Settings:
    """Return the application's configuration."""
    return request.app.state.settings


def get_current_guardian(
    credentials: HTTPAuthorizationCredentials = Depends(_bearer_scheme),
    settings: Settings = Depends(get_settings),
) -> str:
    """Return the authenticated guardian's ID from a Bearer JWT."""
    try:
        return decode_access_token(credentials.credentials, settings)
    except InvalidTokenError as error:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(error)) from error


def require_device_access(
    device_id: str,
    guardian_id: str = Depends(get_current_guardian),
    services: BackendServices = Depends(get_services),
) -> str:
    """Authorize the guardian for a path device ID and return it unchanged."""
    try:
        services.guardians.authorize_device(guardian_id, device_id)
    except DeviceAccessDeniedError as error:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(error)) from error
    return device_id


def require_device_secret(
    x_device_secret: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> None:
    """Authenticate device ingestion with a shared prototype secret."""
    if x_device_secret is None or x_device_secret != settings.device_ingest_secret:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid device ingestion secret.")
