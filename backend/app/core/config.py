"""Central prototype settings."""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", frozen=True
    )

    app_name: str = "CLMS"
    database_url: str = "sqlite:///./clms.db"
    geofence_confirmation_fixes: int = Field(default=2, ge=2)
    max_fix_gap_seconds: float = Field(default=30, gt=0, allow_inf_nan=False)
    max_fix_age_seconds: float = Field(default=60, gt=0, allow_inf_nan=False)
    max_location_accuracy_meters: float = Field(default=50, gt=0, allow_inf_nan=False)
