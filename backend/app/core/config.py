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
    jwt_secret_key: str = Field(default="dev-secret-change-me-32-bytes-minimum", min_length=32)
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = Field(default=1440, gt=0)
    device_ingest_secret: str = "dev-ingest-secret"
    login_max_attempts: int = Field(default=5, ge=1)
    login_lockout_seconds: float = Field(default=300, gt=0, allow_inf_nan=False)
    # Safety Monitor thresholds (demo defaults; CLMS production stale threshold is 900s = 15 min)
    stale_location_seconds: float = Field(default=20.0, gt=0, allow_inf_nan=False)
    device_offline_seconds: float = Field(default=45.0, gt=0, allow_inf_nan=False)
    safety_monitor_interval_seconds: float = Field(default=2.0, gt=0, allow_inf_nan=False)
    low_battery_threshold: float = Field(default=20.0, ge=0, le=100, allow_inf_nan=False)
    low_battery_recovery_threshold: float = Field(default=25.0, ge=0, le=100, allow_inf_nan=False)
    # SOS Watchdog & Mock SMS Fallback (demo default 15s; CLMS production timeout is 60s)
    sos_watchdog_timeout_seconds: float = Field(default=15.0, gt=0, allow_inf_nan=False)
    sos_fallback_phone: str = "+84901234567"
