"""Normalized GPS fixes from S1 adapters or S4 ingestion."""

from pydantic import BaseModel, ConfigDict

from app.schemas.common import BatteryPercent, Latitude, Longitude, NonEmptyString, NonNegativeMeters, UTCTimestamp


class LocationFix(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    fix_id: NonEmptyString
    device_id: NonEmptyString
    latitude: Latitude
    longitude: Longitude
    timestamp: UTCTimestamp
    accuracy_m: NonNegativeMeters | None = None
    battery: BatteryPercent | None = None
    sos: bool | None = None
