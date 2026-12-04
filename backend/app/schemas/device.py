"""Device read and assembled status contracts for the guardian API."""

from pydantic import BaseModel, ConfigDict

from app.models.device import DeviceType
from app.schemas.common import NonEmptyString
from app.schemas.processing import GeofenceStatus


class DeviceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, frozen=True)

    id: NonEmptyString
    name: NonEmptyString
    device_type: DeviceType
    is_active: bool


class DeviceStatusRead(BaseModel):
    model_config = ConfigDict(frozen=True)

    device: DeviceRead
    zones: tuple[GeofenceStatus, ...]
