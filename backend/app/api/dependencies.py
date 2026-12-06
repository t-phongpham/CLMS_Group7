from collections.abc import Iterator

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.auth.security import InvalidTokenError, decode_access_token, secrets_match
from app.auth.service import DeviceAccessDeniedError
from app.core.config import Settings
from app.models.guardian import GuardianRole
from app.services import BackendServices

UNPROCESSABLE = 422

_bearer_scheme = HTTPBearer(auto_error=False)
_device_key_scheme = APIKeyHeader(name="X-Device-Key", scheme_name="DeviceKey", auto_error=False)
_device_secret_scheme = APIKeyHeader(name="X-Device-Secret", scheme_name="SharedIngestSecret", auto_error=False)


def get_db(request: Request) -> Iterator[Session]:
    with request.app.state.sessions() as session:
        yield session


def get_services(request: Request) -> BackendServices:
    return request.app.state.services


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_current_guardian(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    settings: Settings = Depends(get_settings),
) -> str:
    if credentials is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "A Bearer access token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        return decode_access_token(credentials.credentials, settings)
    except InvalidTokenError as error:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, str(error), headers={"WWW-Authenticate": "Bearer"}
        ) from error


def get_device_role(
    device_id: str,
    guardian_id: str = Depends(get_current_guardian),
    services: BackendServices = Depends(get_services),
) -> GuardianRole:
    try:
        return services.guardians.authorize_device(guardian_id, device_id)
    except DeviceAccessDeniedError as error:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(error)) from error


def require_device_access(device_id: str, _role: GuardianRole = Depends(get_device_role)) -> str:
    return device_id


def require_device_owner(device_id: str, role: GuardianRole = Depends(get_device_role)) -> str:
    if role != GuardianRole.OWNER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a device owner can change Safe Zones.")
    return device_id


def require_device_source(
    device_id: str,
    device_key: str | None = Depends(_device_key_scheme),
    shared_secret: str | None = Depends(_device_secret_scheme),
    services: BackendServices = Depends(get_services),
    settings: Settings = Depends(get_settings),
) -> str:
    if device_key is not None:
        if services.device_keys.verify(device_id, device_key):
            return device_id
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid device key for this device.")
    if shared_secret is not None and settings.device_ingest_secret:
        if secrets_match(shared_secret, settings.device_ingest_secret):
            return device_id
    raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid device ingestion credentials.")
