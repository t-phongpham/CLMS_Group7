from fastapi import APIRouter, Depends, HTTPException, status

from app.alerts.acknowledgments import Acknowledgment
from app.api.dependencies import get_current_guardian, get_services, require_device_access
from app.schemas.alert_read import AlertRead
from app.services import BackendServices

router = APIRouter(prefix="/api/v1/devices/{device_id}/alerts", tags=["alerts"])


@router.get("")
def list_alerts(
    unacknowledged_only: bool = False,
    device_id: str = Depends(require_device_access),
    services: BackendServices = Depends(get_services),
) -> tuple[AlertRead, ...]:
    alerts = (
        AlertRead.from_event(event, services.acknowledgments.get(event.event_id))
        for event in services.alerts.get_alerts(device_id=device_id)
    )
    return tuple(alert for alert in alerts if not (unacknowledged_only and alert.acknowledged))


@router.post("/{event_id}/acknowledgment")
def acknowledge_alert(
    event_id: str,
    device_id: str = Depends(require_device_access),
    guardian_id: str = Depends(get_current_guardian),
    services: BackendServices = Depends(get_services),
) -> Acknowledgment:
    events = services.alerts.get_alerts(device_id=device_id)
    if not any(event.event_id == event_id for event in events):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Alert not found for this device.")
    return services.acknowledgments.acknowledge(event_id, guardian_id)
