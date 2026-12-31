from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.device import DeviceType
from app.models.guardian import GuardianRole
from app.schemas.common import NonEmptyString
from app.schemas.processing import GeofenceStatus


class DeviceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, frozen=True)

    id: NonEmptyString
    name: NonEmptyString
    device_type: DeviceType
    is_active: bool


class GuardianDeviceRead(DeviceRead):
    role: GuardianRole


class ZoneStatusRead(GeofenceStatus):
    zone_name: str
    center_latitude: float
    center_longitude: float
    radius_m: float


class LastFixRead(BaseModel):
    model_config = ConfigDict(frozen=True)

    fix_id: str
    latitude: float
    longitude: float
    accuracy_m: float | None
    battery: float | None
    sos: bool | None
    timestamp: datetime
    received_at: datetime


class DeviceStatusRead(BaseModel):
    model_config = ConfigDict(frozen=True)

    device: DeviceRead
    role: GuardianRole | None = None
    zones: tuple[ZoneStatusRead, ...]
    last_fix: LastFixRead | None = None
    server_time: datetime | None = None


class SOSRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    note: str | None = None
    fix_id: str | None = None
