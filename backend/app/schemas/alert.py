"""Shared alert envelope for geofence and safety events."""

from enum import StrEnum
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.common import NonEmptyString, UTCTimestamp


class AlertType(StrEnum):
    GEOFENCE_EXIT = "GEOFENCE_EXIT"
    GEOFENCE_ENTER = "GEOFENCE_ENTER"
    DEVICE_OFFLINE = "DEVICE_OFFLINE"
    STALE_LOCATION = "STALE_LOCATION"
    LOCATION_UNCERTAIN = "LOCATION_UNCERTAIN"
    LOW_BATTERY = "LOW_BATTERY"
    SOS = "SOS"


class Severity(StrEnum):
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class AlertEvent(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    event_id: NonEmptyString = Field(default_factory=lambda: str(uuid4()))
    event_type: AlertType
    device_id: NonEmptyString
    zone_id: NonEmptyString | None = None
    zone_name: NonEmptyString | None = None
    severity: Severity
    message: NonEmptyString
    timestamp: UTCTimestamp

    @model_validator(mode="after")
    def require_geofence_zone(self) -> "AlertEvent":
        if self.event_type in (AlertType.GEOFENCE_ENTER, AlertType.GEOFENCE_EXIT):
            if self.zone_id is None or self.zone_name is None:
                raise ValueError("Geofence events require zone_id and zone_name.")
        return self
