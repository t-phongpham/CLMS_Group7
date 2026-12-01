"""Safe Zone create, patch, and read contracts."""

from pydantic import BaseModel, ConfigDict, model_validator

from app.schemas.common import Latitude, Longitude, NonEmptyString, RadiusMeters, UTCTimestamp


class SafeZoneCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    device_id: NonEmptyString
    name: NonEmptyString
    center_latitude: Latitude
    center_longitude: Longitude
    radius_m: RadiusMeters
    is_active: bool = True


class SafeZoneUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: NonEmptyString | None = None
    center_latitude: Latitude | None = None
    center_longitude: Longitude | None = None
    radius_m: RadiusMeters | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def reject_nulls(self) -> "SafeZoneUpdate":
        for field in sorted(self.model_fields_set):
            if getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null.")
        return self


class SafeZoneRead(SafeZoneCreate):
    model_config = ConfigDict(from_attributes=True, frozen=True)

    id: NonEmptyString
    created_at: UTCTimestamp
    updated_at: UTCTimestamp
