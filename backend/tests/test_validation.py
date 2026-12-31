from datetime import UTC, timedelta

import pytest

from app.location.validator import validate_location
from app.schemas.processing import FixStatus
from conftest import START, location_payload


def test_normalizes_timestamp_and_preserves_missing_sensor_values():
    result = validate_location(
        location_payload(timestamp="2026-12-01T17:00:00+07:00", accuracy_m=None),
        now=START, max_fix_age_seconds=60,
    )
    assert result.status == FixStatus.ACCEPTED
    assert result.fix is not None
    assert result.fix.timestamp == START
    assert result.fix.timestamp.tzinfo is UTC
    assert result.fix.accuracy_m is None
    assert result.fix.battery is None
    assert result.fix.sos is None


@pytest.mark.parametrize(("field", "value"), [
    ("latitude", 90.1), ("longitude", -180.1),
    ("latitude", float("inf")), ("longitude", float("nan")), ("latitude", True),
    ("fix_id", " "), ("device_id", ""), ("fix_id", None), ("device_id", 3),
    ("accuracy_m", -1), ("accuracy_m", float("inf")),
    ("battery", -1), ("battery", 101),
    ("timestamp", "bad"), ("timestamp", START.replace(tzinfo=None)), ("timestamp", 1_800_000_000),
    ("timestamp", "0001-01-01T00:00:00+01:00"),
])
def test_rejects_invalid_schema_fields(field, value):
    result = validate_location(location_payload(**{field: value}), now=START, max_fix_age_seconds=60)
    assert result.status == FixStatus.INVALID
    assert result.fix is None
    assert field in {issue.field for issue in result.errors}


@pytest.mark.parametrize("field", ("fix_id", "device_id", "latitude", "longitude", "timestamp"))
def test_requires_each_mandatory_field(field):
    payload = location_payload()
    del payload[field]
    result = validate_location(payload, now=START, max_fix_age_seconds=60)
    assert result.status == FixStatus.INVALID
    assert result.errors[0].field == field


@pytest.mark.parametrize(("age", "status"), [
    (0, FixStatus.ACCEPTED), (60, FixStatus.ACCEPTED),
    (60.001, FixStatus.STALE), (-0.001, FixStatus.FUTURE),
])
def test_checks_age_bounds(age, status):
    result = validate_location(
        location_payload(), now=START + timedelta(seconds=age), max_fix_age_seconds=60
    )
    assert result.status == status


@pytest.mark.parametrize(("lat", "lon"), [(0, 0), (0.0, 0.0)])
def test_rejects_null_island_no_fix_coordinate(lat, lon):
    result = validate_location(
        location_payload(latitude=lat, longitude=lon), now=START, max_fix_age_seconds=60
    )
    assert result.status == FixStatus.INVALID
    assert result.fix is None
    assert result.device_id is not None
    assert result.fix_id is not None
    assert result.timestamp == START
    assert len(result.errors) == 1
    assert result.errors[0].field == "latitude,longitude"
    assert result.errors[0].message == "Null Island (0, 0) indicates GPS no-fix and is rejected."


@pytest.mark.parametrize(("lat", "lon"), [(0.0, 106.66), (10.77, 0.0)])
def test_accepts_single_zero_coordinate_outside_null_island(lat, lon):
    result = validate_location(
        location_payload(latitude=lat, longitude=lon), now=START, max_fix_age_seconds=60
    )
    assert result.status == FixStatus.ACCEPTED
    assert result.fix is not None
