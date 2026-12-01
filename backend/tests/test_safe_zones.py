"""Safe Zone business validation, persistence, and live state reset."""

from datetime import UTC
from uuid import UUID

import pytest
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from app.models.safe_zone import SafeZone
from app.safe_zones.service import DeviceNotFoundError, SafeZoneNotFoundError
from app.schemas.processing import ConfirmedState
from app.schemas.safe_zone import SafeZoneCreate, SafeZoneUpdate
from conftest import OUTSIDE_LATITUDE
from scripts.seed_data import DEMO_DEVICE_ID, DEMO_ZONE_ID, seed_demo


def zone_data(**overrides: object) -> dict[str, object]:
    return {
        "device_id": DEMO_DEVICE_ID,
        "name": "Home",
        "center_latitude": 10.7700,
        "center_longitude": 106.6600,
        "radius_m": 200,
        **overrides,
    }


def test_create_get_list_update_and_delete(backend):
    service = backend.services.safe_zones
    created = service.create_safe_zone(SafeZoneCreate.model_validate(zone_data()))
    assert UUID(created.id).version == 4
    assert created.created_at.tzinfo is UTC
    assert service.get_safe_zone(created.id) == created
    assert {zone.id for zone in service.get_safe_zones(DEMO_DEVICE_ID)} == {created.id, DEMO_ZONE_ID}
    updated = service.update_safe_zone(
        created.id, SafeZoneUpdate(name="New Home", radius_m=250, is_active=False)
    )
    assert updated.name == "New Home" and updated.radius_m == 250 and not updated.is_active
    assert updated.created_at == created.created_at
    assert updated.updated_at.tzinfo is UTC
    assert [zone.id for zone in service.get_safe_zones(DEMO_DEVICE_ID, active_only=True)] == [DEMO_ZONE_ID]
    service.delete_safe_zone(created.id)
    with pytest.raises(SafeZoneNotFoundError):
        service.get_safe_zone(created.id)
    with pytest.raises(SafeZoneNotFoundError):
        service.update_safe_zone(created.id, SafeZoneUpdate())
    with pytest.raises(SafeZoneNotFoundError):
        service.delete_safe_zone(created.id)


@pytest.mark.parametrize(("field", "value"), [
    ("radius_m", 0), ("radius_m", -1), ("radius_m", float("inf")),
    ("center_latitude", 91), ("center_longitude", -181), ("center_longitude", float("nan")),
])
def test_rejects_invalid_geometry(field, value):
    with pytest.raises(ValidationError):
        SafeZoneCreate.model_validate(zone_data(**{field: value}))
    with pytest.raises(ValidationError):
        SafeZoneUpdate.model_validate({field: value})


def test_patch_rejects_null_and_device_transfer():
    with pytest.raises(ValidationError):
        SafeZoneUpdate.model_validate({"radius_m": None})
    with pytest.raises(ValidationError):
        SafeZoneUpdate.model_validate({"device_id": "other"})


def test_rejects_missing_device_and_enforces_foreign_key_with_rollback(backend):
    with pytest.raises(DeviceNotFoundError):
        backend.services.safe_zones.create_safe_zone(SafeZoneCreate.model_validate(zone_data(device_id="missing")))
    with pytest.raises(IntegrityError), backend.sessions.begin() as session:
        session.add(SafeZone(**zone_data(device_id="missing")))
    assert backend.services.safe_zones.get_safe_zones("missing") == ()
    created = backend.services.safe_zones.create_safe_zone(SafeZoneCreate.model_validate(zone_data()))
    assert created.device_id == DEMO_DEVICE_ID


def test_zone_changes_reset_live_state_and_disable_processing(backend):
    zones = backend.services.safe_zones
    location = backend.services.locations
    backend.submit("a", 0)
    backend.submit("b", 5)
    backend.submit("c", 10, latitude=OUTSIDE_LATITUDE)
    zones.update_safe_zone(DEMO_ZONE_ID, SafeZoneUpdate(radius_m=120))
    status = location.get_geofence_status(DEMO_DEVICE_ID, DEMO_ZONE_ID)
    assert status.confirmed_state == ConfirmedState.UNKNOWN
    assert status.pending_count == 0 and status.last_processed_at is None
    assert backend.submit("d", 15, latitude=OUTSIDE_LATITUDE).events == ()
    initial_outside = backend.submit("e", 20, latitude=OUTSIDE_LATITUDE)
    assert initial_outside.zones[0].confirmed_state == ConfirmedState.OUTSIDE
    assert initial_outside.events == ()
    zones.update_safe_zone(DEMO_ZONE_ID, SafeZoneUpdate(is_active=False))
    assert backend.submit("f", 25).zones == ()
    assert location.get_geofence_status(DEMO_DEVICE_ID, DEMO_ZONE_ID) is None
    zones.update_safe_zone(DEMO_ZONE_ID, SafeZoneUpdate(is_active=True))
    assert backend.submit("g", 30).zones[0].confirmed_state == ConfirmedState.UNKNOWN
    zones.delete_safe_zone(DEMO_ZONE_ID)
    assert backend.submit("h", 35).zones == ()
    assert location.get_geofence_status(DEMO_DEVICE_ID, DEMO_ZONE_ID) is None
    seed_demo(backend.sessions)
    assert location.get_geofence_status(DEMO_DEVICE_ID, DEMO_ZONE_ID).pending_count == 0


def test_seed_and_noop_patch_preserve_existing_zone_and_state(backend):
    service = backend.services.safe_zones
    renamed = service.update_safe_zone(DEMO_ZONE_ID, SafeZoneUpdate(name="Custom"))
    backend.submit("a", 1)
    seed_demo(backend.sessions)
    assert service.update_safe_zone(DEMO_ZONE_ID, SafeZoneUpdate(name="Custom")) == renamed
    assert backend.services.locations.get_geofence_status(DEMO_DEVICE_ID, DEMO_ZONE_ID).pending_count == 1
