"""Processing results shared with API and safety modules."""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from app.schemas.alert import AlertEvent


class FixStatus(StrEnum):
    ACCEPTED = "ACCEPTED"
    INVALID = "INVALID"
    DUPLICATE = "DUPLICATE"
    OUT_OF_ORDER = "OUT_OF_ORDER"
    STALE = "STALE"
    FUTURE = "FUTURE"
    UNKNOWN_DEVICE = "UNKNOWN_DEVICE"
    INACTIVE_DEVICE = "INACTIVE_DEVICE"


class ObservationQuality(StrEnum):
    USABLE = "USABLE"
    MISSING_ACCURACY = "MISSING_ACCURACY"
    POOR_ACCURACY = "POOR_ACCURACY"
    INVALID = "INVALID"
    STALE = "STALE"
    FUTURE = "FUTURE"


class Classification(StrEnum):
    INSIDE = "INSIDE"
    OUTSIDE = "OUTSIDE"
    UNCERTAIN = "UNCERTAIN"


class ConfirmedState(StrEnum):
    UNKNOWN = "UNKNOWN"
    INSIDE = "INSIDE"
    OUTSIDE = "OUTSIDE"


class ValidationIssue(BaseModel):
    model_config = ConfigDict(frozen=True)

    field: str
    message: str


class GeofenceEvaluation(BaseModel):
    model_config = ConfigDict(frozen=True)

    classification: Classification
    distance_m: float


class GeofenceStatus(BaseModel):
    model_config = ConfigDict(frozen=True)

    device_id: str
    zone_id: str
    confirmed_state: ConfirmedState = ConfirmedState.UNKNOWN
    pending_state: ConfirmedState | None = None
    pending_count: int = 0
    pending_fix_at: datetime | None = None
    last_processed_at: datetime | None = None
    observation_quality: ObservationQuality | None = None
    evaluation: GeofenceEvaluation | None = None


class ProcessingResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    status: FixStatus
    accepted: bool
    duplicate: bool
    refreshes_location: bool
    device_id: str | None = None
    fix_id: str | None = None
    fix_timestamp: datetime | None = None
    rejection_reason: str | None = None
    validation_errors: tuple[ValidationIssue, ...] = ()
    observation_quality: ObservationQuality | None = None
    zones: tuple[GeofenceStatus, ...] = ()
    events: tuple[AlertEvent, ...] = ()
