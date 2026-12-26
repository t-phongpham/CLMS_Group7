from datetime import UTC, datetime

from fastapi import APIRouter, Body, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.api.dependencies import (
    UNPROCESSABLE,
    get_current_guardian,
    get_db,
    get_device_role,
    get_services,
    require_device_source,
)
from app.models.device import Device
from app.models.guardian import GuardianRole
from app.schemas.alert import AlertEvent
from app.schemas.device import (
    DeviceRead,
    DeviceStatusRead,
    GuardianDeviceRead,
    LastFixRead,
    SOSRequest,
    ZoneStatusRead,
)
from app.schemas.guardian import GuardianRead
from app.schemas.location import LocationFix
from app.schemas.processing import FixStatus, ProcessingResult
from app.services import BackendServices

router = APIRouter(prefix="/api/v1", tags=["devices"])

_INGESTION_STATUS_CODES = {
    FixStatus.ACCEPTED: status.HTTP_200_OK,
    FixStatus.DUPLICATE: status.HTTP_200_OK,
    FixStatus.INVALID: UNPROCESSABLE,
    FixStatus.OUT_OF_ORDER: UNPROCESSABLE,
    FixStatus.STALE: UNPROCESSABLE,
    FixStatus.FUTURE: UNPROCESSABLE,
    FixStatus.UNKNOWN_DEVICE: status.HTTP_404_NOT_FOUND,
    FixStatus.INACTIVE_DEVICE: status.HTTP_403_FORBIDDEN,
}


@router.get("/me")
def read_me(
    guardian_id: str = Depends(get_current_guardian),
    services: BackendServices = Depends(get_services),
) -> GuardianRead:
    guardian = services.guardians.get_guardian(guardian_id)
    if guardian is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "The guardian account no longer exists.")
    return GuardianRead.model_validate(guardian)


@router.get("/me/devices")
def list_my_devices(
    guardian_id: str = Depends(get_current_guardian),
    services: BackendServices = Depends(get_services),
) -> tuple[GuardianDeviceRead, ...]:
    return tuple(
        GuardianDeviceRead(**DeviceRead.model_validate(device).model_dump(), role=role)
        for device, role in services.guardians.list_device_access(guardian_id)
    )


@router.get("/devices/{device_id}/status")
def get_device_status(
    device_id: str,
    role: GuardianRole = Depends(get_device_role),
    services: BackendServices = Depends(get_services),
    session: Session = Depends(get_db),
) -> DeviceStatusRead:
    device = session.get(Device, device_id)
    if device is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Device not found.")
    zones = []
    for zone in services.safe_zones.get_safe_zones(device_id, active_only=True):
        snapshot = services.locations.get_geofence_status(device_id, zone.id)
        if snapshot is not None:
            zones.append(ZoneStatusRead(
                **snapshot.model_dump(),
                zone_name=zone.name,
                center_latitude=zone.center_latitude,
                center_longitude=zone.center_longitude,
                radius_m=zone.radius_m,
            ))
    latest = services.telemetry.get(device_id)
    last_fix = None
    if latest is not None:
        last_fix = LastFixRead(**latest.fix.model_dump(exclude={"device_id"}), received_at=latest.received_at)
    return DeviceStatusRead(
        device=DeviceRead.model_validate(device),
        role=role,
        zones=tuple(zones),
        last_fix=last_fix,
        server_time=datetime.now(UTC),
    )


@router.post(
    "/devices/{device_id}/locations",
    responses={
        UNPROCESSABLE: {"model": ProcessingResult, "description": "Rejected measurement"},
        404: {"model": ProcessingResult, "description": "Unknown device"},
        403: {"model": ProcessingResult, "description": "Inactive device"},
    },
)
def ingest_location(
    response: Response,
    payload: dict[str, object] = Body(...),
    device_id: str = Depends(require_device_source),
    services: BackendServices = Depends(get_services),
) -> ProcessingResult:
    body_device_id = payload.get("device_id")
    if not isinstance(body_device_id, str) or body_device_id.strip() != device_id:
        raise HTTPException(UNPROCESSABLE, "The path and body device_id must match.")
    result = services.locations.process_location(payload)
    if result.refreshes_location:
        fix = LocationFix.model_validate(payload)
        services.telemetry.record(fix)
        services.safety.on_location_ingested(fix)
    response.status_code = _INGESTION_STATUS_CODES[result.status]
    return result


@router.post("/devices/{device_id}/sos", status_code=status.HTTP_201_CREATED)
def trigger_device_sos(
    payload: SOSRequest | None = Body(default=None),
    device_id: str = Depends(require_device_source),
    services: BackendServices = Depends(get_services),
    session: Session = Depends(get_db),
) -> AlertEvent:
    device = session.get(Device, device_id)
    if device is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Device not found.")
    if not device.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "The device is inactive.")
    return services.safety.trigger_sos(
        device_id,
        note=payload.note if payload is not None else None,
        fix_id=payload.fix_id if payload is not None else None,
    )
