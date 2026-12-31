from collections.abc import Iterator
from csv import DictReader
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from scripts.seed_data import CAMPUS_ZONE_ID, DEMO_DEVICE_ID, DEMO_DEVICE_KEY, seed_campus_zone, seed_demo

SLOT1_DATA = Path(__file__).resolve().parents[2] / "slot1" / "data"


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    config = Settings(_env_file=None, database_url=f"sqlite:///{(tmp_path / 'slot1.db').as_posix()}")
    app = create_app(config)
    with TestClient(app) as test_client:
        seed_demo(app.state.sessions)
        seed_campus_zone(app.state.sessions)
        yield test_client


def _number(value: str) -> object:
    if value == "":
        return None
    try:
        return float(value)
    except ValueError:
        return value


def _replay(client: TestClient, name: str) -> list:
    with (SLOT1_DATA / name).open(encoding="utf-8") as source:
        rows = list(DictReader(source))
    start = datetime.now(UTC) - timedelta(seconds=len(rows) + 2)
    responses = []
    for index, row in enumerate(rows):
        keep = row["keep_timestamp"].strip().lower() == "true"
        timestamp = row["timestamp"] if keep else (start + timedelta(seconds=index)).isoformat()
        payload = {
            "fix_id": row["fix_id"],
            "device_id": row["device_id"],
            "latitude": _number(row["latitude"]),
            "longitude": _number(row["longitude"]),
            "timestamp": timestamp,
            "accuracy_m": _number(row["accuracy_m"]),
            "battery": _number(row["battery"]),
            "sos": row["sos"].strip().lower() == "true",
        }
        responses.append(client.post(
            f"/api/v1/devices/{DEMO_DEVICE_ID}/locations", headers={"X-Device-Key": DEMO_DEVICE_KEY}, json=payload
        ))
    return responses


def _campus_events(responses: list) -> list[tuple[str, str]]:
    return [
        (response.json()["fix_id"], event["event_type"])
        for response in responses
        for event in response.json()["events"]
        if event["zone_id"] == CAMPUS_ZONE_ID
    ]


def _campus_state(responses: list) -> str:
    zones = responses[-1].json()["zones"]
    return next(zone["confirmed_state"] for zone in zones if zone["zone_id"] == CAMPUS_ZONE_ID)


def test_normal_route_exits_and_reenters_the_campus_once(client: TestClient):
    responses = _replay(client, "test_normal_route.csv")
    assert all(response.status_code == 200 for response in responses)
    assert _campus_events(responses) == [("NR-007", "GEOFENCE_EXIT"), ("NR-016", "GEOFENCE_ENTER")]
    assert _campus_state(responses) == "INSIDE"


def test_border_jitter_raises_no_alerts(client: TestClient):
    jitter = _replay(client, "test_border_jitter.csv")
    assert _campus_events(jitter) == []


def test_stationary_route_confirms_inside_silently(client: TestClient):
    responses = _replay(client, "test_stationary.csv")
    assert _campus_events(responses) == [] and _campus_state(responses) == "INSIDE"


def test_invalid_and_stale_rows_are_rejected_with_422(client: TestClient):
    responses = _replay(client, "test_invalid_stale.csv")
    codes = {response.json()["fix_id"]: response.status_code for response in responses}
    assert codes["IS-001"] == 200 and codes["IS-012"] == 200
    assert all(codes[f"IS-{index:03}"] == 422 for index in range(2, 12))
    statuses = {response.json()["fix_id"]: response.json()["status"] for response in responses}
    assert statuses["IS-002"] == "INVALID"
    assert statuses["IS-003"] == "INVALID" and statuses["IS-009"] == "OUT_OF_ORDER"


def test_null_island_rejected_preserves_telemetry_and_clears_pending_confirmation(client: TestClient):
    start = datetime.now(UTC) - timedelta(seconds=10)

    def post_fix(fix_id: str, offset_s: int, latitude: float, longitude: float):
        return client.post(
            f"/api/v1/devices/{DEMO_DEVICE_ID}/locations",
            headers={"X-Device-Key": DEMO_DEVICE_KEY},
            json={
                "fix_id": fix_id,
                "device_id": DEMO_DEVICE_ID,
                "latitude": latitude,
                "longitude": longitude,
                "timestamp": (start + timedelta(seconds=offset_s)).isoformat(),
                "accuracy_m": 5.0,
                "battery": 95.0,
                "sos": False,
            },
        )

    # Confirm INSIDE HCMUT Campus with 2 valid fixes
    assert post_fix("NI-001", 0, 10.7730, 106.6590).status_code == 200
    r2 = post_fix("NI-002", 1, 10.7730, 106.6590)
    assert r2.status_code == 200
    campus_after_confirm = next(z for z in r2.json()["zones"] if z["zone_id"] == CAMPUS_ZONE_ID)
    assert campus_after_confirm["confirmed_state"] == "INSIDE"

    # Send 1 OUTSIDE fix -> creates pending OUTSIDE confirmation (count=1) and updates telemetry
    r3 = post_fix("NI-003", 2, 10.7760, 106.6620)
    assert r3.status_code == 200
    campus_pending = next(z for z in r3.json()["zones"] if z["zone_id"] == CAMPUS_ZONE_ID)
    assert campus_pending["pending_state"] == "OUTSIDE"
    assert campus_pending["pending_count"] == 1

    # Send (0, 0) GPS no-fix -> rejected HTTP 422, telemetry preserved, pending confirmation cleared
    r4 = post_fix("NI-004", 3, 0.0, 0.0)
    assert r4.status_code == 422
    body = r4.json()
    assert body["status"] == "INVALID"
    assert body["accepted"] is False
    assert body["refreshes_location"] is False
    assert body["validation_errors"] == [
        {
            "field": "latitude,longitude",
            "message": "Null Island (0, 0) indicates GPS no-fix and is rejected.",
        }
    ]
    campus_after_invalid = next(z for z in body["zones"] if z["zone_id"] == CAMPUS_ZONE_ID)
    assert campus_after_invalid["confirmed_state"] == "INSIDE"
    assert campus_after_invalid["pending_state"] is None
    assert campus_after_invalid["pending_count"] == 0
    assert campus_after_invalid["observation_quality"] == "INVALID"

    latest = client.app.state.services.telemetry.get(DEMO_DEVICE_ID)
    assert latest is not None
    assert latest.fix.fix_id == "NI-003"
    assert latest.fix.latitude == 10.7760
    assert latest.fix.longitude == 106.6620

    # Next single OUTSIDE fix must start pending count from 1 (no premature GEOFENCE_EXIT)
    r5 = post_fix("NI-005", 4, 10.7761, 106.6621)
    assert r5.status_code == 200
    assert r5.json()["events"] == []
    campus_restarted = next(z for z in r5.json()["zones"] if z["zone_id"] == CAMPUS_ZONE_ID)
    assert campus_restarted["confirmed_state"] == "INSIDE"
    assert campus_restarted["pending_state"] == "OUTSIDE"
    assert campus_restarted["pending_count"] == 1
