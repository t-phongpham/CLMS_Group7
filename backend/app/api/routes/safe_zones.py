"""Guardian-authorized Safe Zone CRUD, scoped to one device."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import get_services, require_device_access
from app.safe_zones.service import SafeZoneNotFoundError
from app.schemas.safe_zone import SafeZoneCreate, SafeZoneRead, SafeZoneUpdate
from app.services import BackendServices

router = APIRouter(prefix="/api/v1/devices/{device_id}/safe-zones", tags=["safe-zones"])


def _owned_zone(services: BackendServices, device_id: str, zone_id: str) -> SafeZoneRead:
    try:
        zone = services.safe_zones.get_safe_zone(zone_id)
    except SafeZoneNotFoundError as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Safe Zone not found.") from error
    if zone.device_id != device_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Safe Zone not found.")
    return zone


@router.get("")
def list_safe_zones(
    device_id: str = Depends(require_device_access),
    services: BackendServices = Depends(get_services),
) -> tuple[SafeZoneRead, ...]:
    return services.safe_zones.get_safe_zones(device_id)


@router.post("", status_code=status.HTTP_201_CREATED)
def create_safe_zone(
    data: SafeZoneCreate,
    device_id: str = Depends(require_device_access),
    services: BackendServices = Depends(get_services),
) -> SafeZoneRead:
    if data.device_id != device_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The path and body device_id must match.")
    return services.safe_zones.create_safe_zone(data)


@router.get("/{zone_id}")
def get_safe_zone(
    zone_id: str,
    device_id: str = Depends(require_device_access),
    services: BackendServices = Depends(get_services),
) -> SafeZoneRead:
    return _owned_zone(services, device_id, zone_id)


@router.patch("/{zone_id}")
def update_safe_zone(
    zone_id: str,
    data: SafeZoneUpdate,
    device_id: str = Depends(require_device_access),
    services: BackendServices = Depends(get_services),
) -> SafeZoneRead:
    _owned_zone(services, device_id, zone_id)
    return services.safe_zones.update_safe_zone(zone_id, data)


@router.delete("/{zone_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_safe_zone(
    zone_id: str,
    device_id: str = Depends(require_device_access),
    services: BackendServices = Depends(get_services),
) -> None:
    _owned_zone(services, device_id, zone_id)
    services.safe_zones.delete_safe_zone(zone_id)
