"""Geofence classification and ordered confirmation behavior."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest

from app.geofence.evaluator import evaluate_geofence
from app.models.device import Device, DeviceType
from app.schemas.alert import AlertType
from app.schemas.location import LocationFix
from app.schemas.processing import Classification, ConfirmedState, FixStatus, ObservationQuality
from app.schemas.safe_zone import SafeZoneCreate
from app.services import create_services
from conftest import BOUNDARY_LATITUDE, INSIDE_LATITUDE, OUTSIDE_LATITUDE, START, location_payload
from scripts.seed_data import DEMO_DEVICE_ID, DEMO_ZONE_ID


@pytest.mark.parametrize(("latitude", "accuracy", "expected"), [
    (INSIDE_LATITUDE, 5, Classification.INSIDE),
    (OUTSIDE_LATITUDE, 5, Classification.OUTSIDE),
    (BOUNDARY_LATITUDE, 5, Classification.UNCERTAIN),
    (INSIDE_LATITUDE, None, Classification.UNCERTAIN),
    (INSIDE_LATITUDE, 51, Classification.UNCERTAIN),
    (10.7700, 50, Classification.INSIDE),
])
def test_classification(backend, latitude, accuracy, expected):
    zone = backend.services.safe_zones.get_safe_zone(DEMO_ZONE_ID)
    fix = LocationFix.model_validate(location_payload(latitude=latitude, accuracy_m=accuracy))
    assert evaluate_geofence(fix, zone, backend.settings).classification == expected


def test_classification_at_reported_accuracy_boundaries(backend):
    zone = backend.services.safe_zones.get_safe_zone(DEMO_ZONE_ID)
    fix = LocationFix.model_validate(location_payload(latitude=OUTSIDE_LATITUDE, accuracy_m=5))
    distance = evaluate_geofence(fix, zone, backend.settings).distance_m
    inner_edge = zone.model_copy(update={"radius_m": distance + 5})
    outer_edge = zone.model_copy(update={"radius_m": distance - 5})
    assert evaluate_geofence(fix, inner_edge, backend.settings).classification == Classification.INSIDE
    assert evaluate_geofence(fix, outer_edge, backend.settings).classification == Classification.UNCERTAIN
    outside = outer_edge.model_copy(update={"radius_m": distance - 5.001})
    assert evaluate_geofence(fix, outside, backend.settings).classification == Classification.OUTSIDE


def confirm_inside(backend):
    first = backend.submit("inside-1", 0)
    assert first.zones[0].confirmed_state == ConfirmedState.UNKNOWN
    assert first.zones[0].pending_state == ConfirmedState.INSIDE
    second = backend.submit("inside-2", 5)
    assert second.zones[0].confirmed_state == ConfirmedState.INSIDE
    assert second.zones[0].pending_count == 0
    assert first.events == second.events == ()


def test_initial_outside_without_exit(backend):
    first = backend.submit("a", 1, latitude=OUTSIDE_LATITUDE)
    second = backend.submit("b", 2, latitude=OUTSIDE_LATITUDE)
    assert first.zones[0].pending_state == ConfirmedState.OUTSIDE
    assert first.zones[0].confirmed_state == ConfirmedState.UNKNOWN
    assert second.zones[0].confirmed_state == ConfirmedState.OUTSIDE
    assert first.events == second.events == ()


def test_requires_two_fixes_for_each_transition(backend):
    confirm_inside(backend)
    first = backend.submit("a", 10, latitude=OUTSIDE_LATITUDE)
    assert first.events == () and first.zones[0].pending_count == 1
    assert first.zones[0].confirmed_state == ConfirmedState.INSIDE
    assert first.zones[0].pending_fix_at == START + timedelta(seconds=10)
    exit_result = backend.submit("b", 15, latitude=OUTSIDE_LATITUDE)
    assert [event.event_type for event in exit_result.events] == [AlertType.GEOFENCE_EXIT]
    assert exit_result.events[0].timestamp == exit_result.fix_timestamp
    assert backend.submit("c", 20, latitude=OUTSIDE_LATITUDE).events == ()
    assert backend.submit("d", 25).events == ()
    enter_result = backend.submit("e", 30)
    assert [event.event_type for event in enter_result.events] == [AlertType.GEOFENCE_ENTER]
    assert backend.submit("f", 35).events == ()
    assert backend.services.alerts.get_alerts() == exit_result.events + enter_result.events


def test_alternating_fixes_do_not_confirm_transition(backend):
    confirm_inside(backend)
    for index, latitude in enumerate([OUTSIDE_LATITUDE, INSIDE_LATITUDE] * 3, start=6):
        result = backend.submit(str(index), index, latitude=latitude)
        assert result.events == ()
        assert result.zones[0].confirmed_state == ConfirmedState.INSIDE
    assert result.zones[0].pending_count == 0


@pytest.mark.parametrize(("overrides", "status", "quality"), [
    ({"latitude": 91}, FixStatus.INVALID, ObservationQuality.INVALID),
    ({"longitude": -181}, FixStatus.INVALID, ObservationQuality.INVALID),
    ({"timestamp": "not a timestamp"}, FixStatus.INVALID, ObservationQuality.INVALID),
    ({"latitude": BOUNDARY_LATITUDE}, FixStatus.ACCEPTED, ObservationQuality.USABLE),
    ({"latitude": OUTSIDE_LATITUDE, "accuracy_m": None}, FixStatus.ACCEPTED, ObservationQuality.MISSING_ACCURACY),
    ({"latitude": OUTSIDE_LATITUDE, "accuracy_m": 51}, FixStatus.ACCEPTED, ObservationQuality.POOR_ACCURACY),
])
def test_invalid_or_uncertain_observation_clears_pending(backend, overrides, status, quality):
    confirm_inside(backend)
    backend.submit("a", 10, latitude=OUTSIDE_LATITUDE)
    rejected_or_uncertain = backend.submit("b", 11, **overrides)
    assert rejected_or_uncertain.status == status
    assert rejected_or_uncertain.observation_quality == quality
    assert rejected_or_uncertain.refreshes_location is (status == FixStatus.ACCEPTED)
    current_zone = rejected_or_uncertain.zones[0]
    assert current_zone.pending_count == 0
    assert current_zone.confirmed_state == ConfirmedState.INSIDE
    if status == FixStatus.ACCEPTED:
        assert current_zone.evaluation.classification == Classification.UNCERTAIN
    else:
        assert current_zone.evaluation is None
        assert rejected_or_uncertain.validation_errors
    next_fix = backend.submit("c", 12, latitude=OUTSIDE_LATITUDE)
    assert next_fix.events == ()
    assert next_fix.zones[0].pending_count == 1


def test_duplicates_and_late_arrivals_do_not_clear_pending(backend):
    confirm_inside(backend)
    pending = backend.submit("a", 10, latitude=OUTSIDE_LATITUDE)
    duplicate = backend.submit("a", 11, latitude=100)
    assert duplicate.status == FixStatus.DUPLICATE and duplicate.duplicate
    assert not duplicate.accepted and not duplicate.refreshes_location
    late = backend.submit("late", 8, latitude=100, now_offset=11)
    assert late.status == FixStatus.OUT_OF_ORDER and not late.refreshes_location
    tied = backend.submit("tied", 10, latitude=INSIDE_LATITUDE, now_offset=11)
    assert tied.status == FixStatus.OUT_OF_ORDER
    assert backend.services.locations.get_geofence_status(DEMO_DEVICE_ID, DEMO_ZONE_ID) == pending.zones[0]
    assert [event.event_type for event in backend.submit("b", 12, latitude=OUTSIDE_LATITUDE).events] == [
        AlertType.GEOFENCE_EXIT
    ]


def test_retry_of_invalid_fix_without_timestamp_cannot_clear_new_pending_state(backend):
    confirm_inside(backend)
    assert backend.submit("bad", 8, timestamp="bad").status == FixStatus.INVALID
    pending = backend.submit("a", 10, latitude=OUTSIDE_LATITUDE)
    assert backend.submit("bad", 11, timestamp="bad").status == FixStatus.DUPLICATE
    assert backend.services.locations.get_geofence_status(DEMO_DEVICE_ID, DEMO_ZONE_ID) == pending.zones[0]


@pytest.mark.parametrize(("gap", "events"), [(30, 1), (30.001, 0)])
def test_confirmation_gap_uses_measurement_time(backend, gap, events):
    confirm_inside(backend)
    backend.submit("a", 10, latitude=OUTSIDE_LATITUDE)
    result = backend.submit("b", 10 + gap, latitude=OUTSIDE_LATITUDE)
    assert len(result.events) == events
    assert result.zones[0].pending_count == 1 - events


def test_stale_fix_breaks_pending_without_refreshing_location(backend):
    confirm_inside(backend)
    backend.submit("a", 10, latitude=OUTSIDE_LATITUDE)
    stale = backend.submit("stale", 15, now_offset=76, latitude=OUTSIDE_LATITUDE)
    assert stale.status == FixStatus.STALE and not stale.refreshes_location
    assert stale.zones[0].confirmed_state == ConfirmedState.INSIDE
    assert stale.zones[0].pending_count == 0
    assert stale.zones[0].observation_quality == ObservationQuality.STALE
    assert stale.events == ()
    assert backend.submit("stale", 15, now_offset=77).status == FixStatus.DUPLICATE
    assert backend.submit("b", 17, now_offset=77, latitude=OUTSIDE_LATITUDE).events == ()


def test_pending_evidence_must_still_be_fresh_on_confirmation(backend):
    confirm_inside(backend)
    backend.submit("a", 10, latitude=OUTSIDE_LATITUDE)
    result = backend.submit("b", 20, now_offset=75, latitude=OUTSIDE_LATITUDE)
    assert result.accepted and result.events == ()
    assert result.zones[0].pending_fix_at == result.fix_timestamp
    assert result.zones[0].pending_count == 1
    assert result.zones[0].confirmed_state == ConfirmedState.INSIDE


def test_future_fix_clears_pending_without_advancing_timestamp(backend):
    confirm_inside(backend)
    backend.submit("a", 10, latitude=OUTSIDE_LATITUDE)
    future = backend.submit("future", 100, now_offset=11, latitude=OUTSIDE_LATITUDE)
    assert future.status == FixStatus.FUTURE and not future.refreshes_location
    assert future.zones[0].last_processed_at == START + timedelta(seconds=10)
    assert future.zones[0].pending_count == 0
    afterwards = backend.submit("b", 12, latitude=OUTSIDE_LATITUDE)
    assert afterwards.accepted and afterwards.events == ()


def test_unknown_and_inactive_devices_are_rejected(backend):
    assert backend.submit("unknown", 0, device_id="unknown").status == FixStatus.UNKNOWN_DEVICE
    with backend.sessions.begin() as session:
        session.get(Device, DEMO_DEVICE_ID).is_active = False
    inactive = backend.submit("inactive", 5)
    assert inactive.status == FixStatus.INACTIVE_DEVICE and not inactive.refreshes_location
    assert backend.services.locations.get_geofence_status(DEMO_DEVICE_ID, DEMO_ZONE_ID) is None


def test_devices_and_zones_are_isolated(backend):
    zones = backend.services.safe_zones
    with backend.sessions.begin() as session:
        device = Device(name="Other Device", device_type=DeviceType.WEARABLE)
        session.add(device)
        session.flush()
        other_device_id = device.id
    other_device_zone = zones.create_safe_zone(SafeZoneCreate(
        device_id=other_device_id, name="Park", center_latitude=10.7700, center_longitude=106.6600, radius_m=100
    ))
    larger_zone = zones.create_safe_zone(SafeZoneCreate(
        device_id=DEMO_DEVICE_ID, name="Neighborhood", center_latitude=10.7700,
        center_longitude=106.6600, radius_m=500
    ))
    for index in range(2):
        backend.submit(f"same-{index}", index)
        result = backend.submit(f"same-{index}", index, device_id=other_device_id, latitude=OUTSIDE_LATITUDE)
        assert result.accepted and result.events == ()
    backend.submit("a", 2, latitude=OUTSIDE_LATITUDE)
    transition = backend.submit("b", 3, latitude=OUTSIDE_LATITUDE)
    assert [(event.device_id, event.zone_id) for event in transition.events] == [(DEMO_DEVICE_ID, DEMO_ZONE_ID)]
    status = {zone.zone_id: zone.confirmed_state for zone in transition.zones}
    assert status == {DEMO_ZONE_ID: ConfirmedState.OUTSIDE, larger_zone.id: ConfirmedState.INSIDE}
    locations = backend.services.locations
    assert locations.get_geofence_status(other_device_id, other_device_zone.id).confirmed_state == ConfirmedState.OUTSIDE
    assert locations.get_geofence_status(other_device_id, larger_zone.id) is None


def test_confirmation_count_is_configurable(backend):
    settings = backend.settings.model_copy(update={"geofence_confirmation_fixes": 3})
    locations = create_services(backend.sessions, settings).locations
    for index, expected in enumerate([ConfirmedState.UNKNOWN, ConfirmedState.UNKNOWN, ConfirmedState.INSIDE]):
        now = START + timedelta(seconds=index)
        result = locations.process_location(location_payload(str(index), index), now=now)
        assert result.zones[0].confirmed_state == expected
        assert result.events == ()


def test_concurrent_duplicate_only_confirms_once(backend):
    confirm_inside(backend)
    backend.submit("a", 10, latitude=OUTSIDE_LATITUDE)
    with ThreadPoolExecutor(max_workers=4) as executor:
        attempts = [
            executor.submit(backend.submit, "same-exit", 15, latitude=OUTSIDE_LATITUDE)
            for _ in range(4)
        ]
    results = [attempt.result() for attempt in attempts]
    assert sum(result.duplicate for result in results) == 3
    assert sum(len(result.events) for result in results) == 1
    assert len(backend.services.alerts.get_alerts()) == 1
