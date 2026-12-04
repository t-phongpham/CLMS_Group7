"""Guardian login."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import get_services, get_settings
from app.auth.security import create_access_token
from app.auth.service import GuardianService, InvalidCredentialsError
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
    """Exchange guardian credentials for a Bearer access token."""
    guardians: GuardianService = services.guardians
    try:
        guardian = guardians.authenticate(data.email, data.password)
    except InvalidCredentialsError as error:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(error)) from error
    return TokenResponse(access_token=create_access_token(guardian.id, settings))
