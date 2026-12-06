from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import get_services, get_settings
from app.auth.security import create_access_token
from app.auth.service import InvalidCredentialsError
from app.core.config import Settings
from app.schemas.guardian import LoginRequest, TokenResponse
from app.services import BackendServices

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post("/login")
def login(
    data: LoginRequest,
    services: BackendServices = Depends(get_services),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    throttle = services.login_throttle
    key = throttle.key_for(data.email)
    retry_after = throttle.retry_after(key)
    if retry_after:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many failed sign-in attempts. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )
    try:
        guardian = services.guardians.authenticate(data.email, data.password)
    except InvalidCredentialsError as error:
        throttle.record_failure(key)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(error)) from error
    throttle.reset(key)
    return TokenResponse(
        access_token=create_access_token(guardian.id, settings),
        expires_in=settings.jwt_expire_minutes * 60,
    )
