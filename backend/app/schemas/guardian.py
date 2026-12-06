"""Guardian login request and token response contracts."""

from pydantic import BaseModel, ConfigDict

from app.schemas.common import NonEmptyString


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    email: NonEmptyString
    password: NonEmptyString


class TokenResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    access_token: str
    token_type: str = "bearer"
