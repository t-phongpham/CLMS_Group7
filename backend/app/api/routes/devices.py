"""Guardian device listing, assembled status, and device location ingestion."""

from fastapi import APIRouter, Body, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_guardian, get_db, get_services, require_device_access, require_device_secret
from app.models.device import Device
from app.schemas.device import DeviceRead, DeviceStatusRead
from app.schemas.processing import ProcessingResult
from app.services import BackendServices

router = APIRouter(prefix="/api/v1", tags=["devices"])


@router.get("/me/devices")
def list_my_devices(
    guardian_id: str = Depends(get_current_guardian),
    services: BackendServices = Depends(get_services),
) -> tuple[DeviceRead, ...]:
    """List the devices linked to the authenticated guardian."""
    devices = services.guardians.list_devices(guardian_id)
    return tuple(DeviceRead.model_validate(device) for device in devices)


@router.get("/devices/{device_id}/status")
def get_device_status(
    device_id: str = Depends(require_device_access),
    services: BackendServices = Depends(get_services),
    session: Session = Depends(get_db),
) -> DeviceStatusRead:
    """Assemble device info and every active zone's live geofence status."""
    device = session.get(Device, device_id)
    if device is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Device not found.")
    zones = services.safe_zones.get_safe_zones(device_id, active_only=True)
    statuses = [
        snapshot for zone in zones
        if (snapshot := services.locations.get_geofence_status(device_id, zone.id)) is not None
    ]
    return DeviceStatusRead(device=DeviceRead.model_validate(device), zones=tuple(statuses))


@router.post("/devices/{device_id}/locations", dependencies=[Depends(require_device_secret)])
def ingest_location(
    device_id: str,
    payload: dict[str, object] = Body(...),
    services: BackendServices = Depends(get_services),
) -> ProcessingResult:
    """Accept a normalized location fix for an authenticated device source."""
    if payload.get("device_id") != device_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The path and body device_id must match.")
    return services.locations.process_location(payload)
