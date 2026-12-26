from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.alerts.service import AlertService
from app.core.config import Settings
from app.location.telemetry import TelemetryService
from app.main import create_app
from app.safety.monitor import SafetyMonitor
from app.schemas.alert import AlertType, Severity
from app.schemas.location import LocationFix
from scripts.seed_data import (
    DEMO_DEVICE_ID,
    DEMO_DEVICE_KEY,
    DEMO_GUARDIAN_EMAIL,
    DEMO_GUARDIAN_PASSWORD,
    seed_campus_zone,
    seed_demo,
)


def _make_fix(
    fix_id: str,
    timestamp: datetime,
    *,
    device_id: str = DEMO_DEVICE_ID,
    latitude: float = 10.7730,
    longitude: float = 106.6590,
    accuracy_m: float | None = 5.0,
    battery: float | None = 80.0,
    sos: bool | None = False,
) -> LocationFix:
    return LocationFix(
        fix_id=fix_id,
        device_id=device_id,
        latitude=latitude,
        longitude=longitude,
        timestamp=timestamp,
        accuracy_m=accuracy_m,
        battery=battery,
        sos=sos,
    )


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    config = Settings(
        _env_file=None,
        database_url=f"sqlite:///{(tmp_path / 'safety.db').as_posix()}",
    )
    app = create_app(config)
    with TestClient(app) as test_client:
        seed_demo(app.state.sessions)
        seed_campus_zone(app.state.sessions)
        yield test_client


def _owner_headers(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": DEMO_GUARDIAN_EMAIL, "password": DEMO_GUARDIAN_PASSWORD},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_stale_location_emits_once_no_duplicate_error_and_retriggers_on_new_fix():
    settings = Settings(
        _env_file=None,
        stale_location_seconds=20.0,
        device_offline_seconds=45.0,
    )
    telemetry = TelemetryService()
    alerts = AlertService()
    monitor = SafetyMonitor(telemetry, alerts, settings)

    t0 = datetime(2026, 12, 1, 10, 0, 0, tzinfo=UTC)
    telemetry.record(_make_fix("F001", t0, accuracy_m=6.5), received_at=t0)

    # Below stale threshold -> nothing emitted
    assert monitor.check_once(now=t0 + timedelta(seconds=19.9)) == ()
    assert alerts.get_alerts() == ()

    # At stale threshold -> emits exactly 1 WARNING alert
    emitted = monitor.check_once(now=t0 + timedelta(seconds=20))
    assert len(emitted) == 1
    stale_alert = emitted[0]
    assert stale_alert.event_id == f"stale-{DEMO_DEVICE_ID}-F001"
    assert stale_alert.event_type == AlertType.STALE_LOCATION
    assert stale_alert.severity == Severity.WARNING
    assert "20s" in stale_alert.message
    assert "10.773000, 106.659000" in stale_alert.message
    assert "±6.5m" in stale_alert.message
    assert "Geofence status unverified" in stale_alert.message

    # Repeated ticks before offline threshold must not raise ValueError or emit duplicates
    assert monitor.check_once(now=t0 + timedelta(seconds=25)) == ()
    assert monitor.check_once(now=t0 + timedelta(seconds=35)) == ()
    assert len(alerts.get_alerts(event_type=AlertType.STALE_LOCATION)) == 1

    # New valid fix arrives -> later goes stale again -> emits a new alert with new fix_id
    t1 = t0 + timedelta(seconds=40)
    telemetry.record(_make_fix("F002", t1), received_at=t1)
    assert monitor.check_once(now=t1 + timedelta(seconds=10)) == ()

    emitted_again = monitor.check_once(now=t1 + timedelta(seconds=22))
    assert len(emitted_again) == 1
    assert emitted_again[0].event_id == f"stale-{DEMO_DEVICE_ID}-F002"
    assert emitted_again[0].event_type == AlertType.STALE_LOCATION
    assert len(alerts.get_alerts(event_type=AlertType.STALE_LOCATION)) == 2


def test_device_offline_emits_critical_once_and_uses_max_elapsed_time():
    settings = Settings(
        _env_file=None,
        stale_location_seconds=20.0,
        device_offline_seconds=45.0,
    )
    telemetry = TelemetryService()
    alerts = AlertService()
    monitor = SafetyMonitor(telemetry, alerts, settings)

    # Fix measured 10s before it was received
    measured_at = datetime(2026, 12, 1, 10, 0, 0, tzinfo=UTC)
    received_at = measured_at + timedelta(seconds=10)
    telemetry.record(_make_fix("F100", measured_at, accuracy_m=None), received_at=received_at)

    # At measured_at + 45s (received_at + 35s), max elapsed is 45s -> both STALE and OFFLINE trigger
    emitted = monitor.check_once(now=measured_at + timedelta(seconds=45))
    by_type = {event.event_type: event for event in emitted}
    assert AlertType.STALE_LOCATION in by_type
    assert AlertType.DEVICE_OFFLINE in by_type

    offline_alert = by_type[AlertType.DEVICE_OFFLINE]
    assert offline_alert.event_id == f"offline-{DEMO_DEVICE_ID}-F100"
    assert offline_alert.severity == Severity.CRITICAL
    assert "45s" in offline_alert.message
    assert "unknown accuracy" in offline_alert.message
    assert "Geofence status unverified" in offline_alert.message

    # Further ticks do not raise ValueError or emit duplicates
    assert monitor.check_once(now=measured_at + timedelta(seconds=60)) == ()
    assert len(alerts.get_alerts(event_type=AlertType.DEVICE_OFFLINE)) == 1


def test_low_battery_hysteresis_no_spam_and_retriggers_after_recovery():
    settings = Settings(
        _env_file=None,
        low_battery_threshold=20.0,
        low_battery_recovery_threshold=25.0,
    )
    telemetry = TelemetryService()
    alerts = AlertService()
    monitor = SafetyMonitor(telemetry, alerts, settings)

    t0 = datetime(2026, 12, 1, 10, 0, 0, tzinfo=UTC)

    # Above threshold -> no alert
    assert monitor.on_location_ingested(_make_fix("B01", t0, battery=50.0)) == ()
    assert monitor.on_location_ingested(_make_fix("B02", t0 + timedelta(seconds=5), battery=21.0)) == ()

    # Drops to 20% -> emits exactly 1 WARNING alert
    first = monitor.on_location_ingested(_make_fix("B03", t0 + timedelta(seconds=10), battery=20.0))
    assert len(first) == 1
    assert first[0].event_id == f"low-battery-{DEMO_DEVICE_ID}-B03"
    assert first[0].event_type == AlertType.LOW_BATTERY
    assert first[0].severity == Severity.WARNING

    # Further drops or jitter below recovery threshold (18%, 15%, 22%, 24.9%) -> no spam
    assert monitor.on_location_ingested(_make_fix("B04", t0 + timedelta(seconds=15), battery=18.0)) == ()
    assert monitor.on_location_ingested(_make_fix("B05", t0 + timedelta(seconds=20), battery=15.0)) == ()
    assert monitor.on_location_ingested(_make_fix("B06", t0 + timedelta(seconds=25), battery=22.0)) == ()
    assert monitor.on_location_ingested(_make_fix("B07", t0 + timedelta(seconds=30), battery=24.9)) == ()
    assert len(alerts.get_alerts(event_type=AlertType.LOW_BATTERY)) == 1

    # Recharges to >= 25% -> resets flag without emitting alert
    assert monitor.on_location_ingested(_make_fix("B08", t0 + timedelta(seconds=35), battery=25.0)) == ()

    # Drops again to <= 20% -> emits a new alert
    second = monitor.on_location_ingested(_make_fix("B09", t0 + timedelta(seconds=40), battery=19.0))
    assert len(second) == 1
    assert second[0].event_id == f"low-battery-{DEMO_DEVICE_ID}-B09"
    assert len(alerts.get_alerts(event_type=AlertType.LOW_BATTERY)) == 2


def test_safety_alerts_http_integration_and_acknowledgment(client: TestClient):
    now = datetime.now(UTC)
    owner = _owner_headers(client)

    def post_fix(fix_id: str, seconds_ago: float, *, latitude: float = 10.7730, longitude: float = 106.6590, battery: float = 80.0):
        return client.post(
            f"/api/v1/devices/{DEMO_DEVICE_ID}/locations",
            headers={"X-Device-Key": DEMO_DEVICE_KEY},
            json={
                "fix_id": fix_id,
                "device_id": DEMO_DEVICE_ID,
                "latitude": latitude,
                "longitude": longitude,
                "timestamp": (now - timedelta(seconds=seconds_ago)).isoformat(),
                "accuracy_m": 5.0,
                "battery": battery,
                "sos": False,
            },
        )

    # Rejected (0, 0) fix with low battery must NOT trigger LOW_BATTERY
    rejected = post_fix("HTTP-BAD", 10, latitude=0.0, longitude=0.0, battery=5.0)
    assert rejected.status_code == 422
    assert client.get(f"/api/v1/devices/{DEMO_DEVICE_ID}/alerts", headers=owner).json() == []

    # Valid fix with battery 18% triggers 1 LOW_BATTERY alert
    assert post_fix("HTTP-LOW1", 8, battery=18.0).status_code == 200
    assert post_fix("HTTP-LOW2", 6, battery=15.0).status_code == 200

    # Trigger monitor check 50s in the future -> emits STALE_LOCATION + DEVICE_OFFLINE
    client.app.state.services.safety.check_once(now=now + timedelta(seconds=50))

    alerts_resp = client.get(f"/api/v1/devices/{DEMO_DEVICE_ID}/alerts", headers=owner)
    assert alerts_resp.status_code == 200
    alerts_data = alerts_resp.json()
    event_types = [item["event_type"] for item in alerts_data]
    assert event_types == ["LOW_BATTERY", "STALE_LOCATION", "DEVICE_OFFLINE"]

    # Guardian can acknowledge safety alerts through existing ACK endpoint
    offline_event_id = alerts_data[2]["event_id"]
    ack_resp = client.post(
        f"/api/v1/devices/{DEMO_DEVICE_ID}/alerts/{offline_event_id}/acknowledgment",
        headers=owner,
    )
    assert ack_resp.status_code == 200
    assert ack_resp.json()["event_id"] == offline_event_id


def test_sos_flag_in_location_triggers_immediate_critical_alert(client: TestClient):
    owner = _owner_headers(client)
    now = datetime.now(UTC)

    resp = client.post(
        f"/api/v1/devices/{DEMO_DEVICE_ID}/locations",
        headers={"X-Device-Key": DEMO_DEVICE_KEY},
        json={
            "fix_id": "SOS-FIX-1",
            "device_id": DEMO_DEVICE_ID,
            "latitude": 10.773456,
            "longitude": 106.659123,
            "timestamp": now.isoformat(),
            "accuracy_m": 5.0,
            "battery": None,
            "sos": True,
        },
    )
    assert resp.status_code == 200

    alerts_data = client.get(f"/api/v1/devices/{DEMO_DEVICE_ID}/alerts", headers=owner).json()
    assert len(alerts_data) == 1
    sos_alert = alerts_data[0]
    assert sos_alert["event_id"] == f"sos-{DEMO_DEVICE_ID}-SOS-FIX-1"
    assert sos_alert["event_type"] == "SOS"
    assert sos_alert["severity"] == "CRITICAL"
    assert "(10.773456, 106.659123)" in sos_alert["message"]


def test_sos_endpoint_requires_device_key_and_returns_201(client: TestClient):
    owner = _owner_headers(client)

    # Wrong device key -> 401
    unauthorized = client.post(
        f"/api/v1/devices/{DEMO_DEVICE_ID}/sos",
        headers={"X-Device-Key": "wrong-key"},
    )
    assert unauthorized.status_code == 401

    # Valid device key with NO body -> 201 and creates SOS CRITICAL alert
    no_body = client.post(
        f"/api/v1/devices/{DEMO_DEVICE_ID}/sos",
        headers={"X-Device-Key": DEMO_DEVICE_KEY},
    )
    assert no_body.status_code == 201
    first = no_body.json()
    assert first["event_type"] == "SOS"
    assert first["severity"] == "CRITICAL"
    assert "unknown coordinates" in first["message"]

    # Record a valid GPS fix, then trigger SOS with optional note & fix_id
    now = datetime.now(UTC)
    assert (
        client.post(
            f"/api/v1/devices/{DEMO_DEVICE_ID}/locations",
            headers={"X-Device-Key": DEMO_DEVICE_KEY},
            json={
                "fix_id": "LOC-BEFORE-SOS",
                "device_id": DEMO_DEVICE_ID,
                "latitude": 10.771234,
                "longitude": 106.660567,
                "timestamp": now.isoformat(),
                "accuracy_m": 5.0,
                "battery": 90.0,
                "sos": False,
            },
        ).status_code
        == 200
    )

    with_body = client.post(
        f"/api/v1/devices/{DEMO_DEVICE_ID}/sos",
        headers={"X-Device-Key": DEMO_DEVICE_KEY},
        json={"note": "Child pressed emergency button", "fix_id": "BTN-01"},
    )
    assert with_body.status_code == 201
    second = with_body.json()
    assert second["event_id"] == f"sos-{DEMO_DEVICE_ID}-BTN-01"
    assert "(10.771234, 106.660567)" in second["message"]
    assert "Child pressed emergency button" in second["message"]

    all_alerts = client.get(f"/api/v1/devices/{DEMO_DEVICE_ID}/alerts", headers=owner).json()
    assert [a["event_id"] for a in all_alerts] == [first["event_id"], second["event_id"]]


def test_sos_watchdog_cancels_escalation_when_acknowledged_in_time(
    client: TestClient, caplog: pytest.LogCaptureFixture
):
    owner = _owner_headers(client)
    now = datetime.now(UTC)

    resp = client.post(
        f"/api/v1/devices/{DEMO_DEVICE_ID}/locations",
        headers={"X-Device-Key": DEMO_DEVICE_KEY},
        json={
            "fix_id": "SOS-ACK-1",
            "device_id": DEMO_DEVICE_ID,
            "latitude": 10.7730,
            "longitude": 106.6590,
            "timestamp": now.isoformat(),
            "accuracy_m": 5.0,
            "battery": 90.0,
            "sos": True,
        },
    )
    assert resp.status_code == 200
    event_id = f"sos-{DEMO_DEVICE_ID}-SOS-ACK-1"

    # Guardian acknowledges SOS before timeout
    ack = client.post(
        f"/api/v1/devices/{DEMO_DEVICE_ID}/alerts/{event_id}/acknowledgment",
        headers=owner,
    )
    assert ack.status_code == 200

    with caplog.at_level(logging.INFO, logger="app.safety.monitor"):
        client.app.state.services.safety.check_once(now=now + timedelta(seconds=5))
        client.app.state.services.safety.check_once(now=now + timedelta(seconds=30))

    assert f"[SOS_WATCHDOG] SOS event {event_id} acknowledged by guardian. Escalation cancelled." in caplog.text
    alerts_data = client.get(f"/api/v1/devices/{DEMO_DEVICE_ID}/alerts", headers=owner).json()
    assert not any(a["event_id"].startswith("sos-escalated-") for a in alerts_data)


def test_sos_watchdog_escalates_with_mock_sms_fallback_when_unacknowledged(
    client: TestClient, caplog: pytest.LogCaptureFixture
):
    owner = _owner_headers(client)
    now = datetime.now(UTC)

    # Seed latest known location first
    assert (
        client.post(
            f"/api/v1/devices/{DEMO_DEVICE_ID}/locations",
            headers={"X-Device-Key": DEMO_DEVICE_KEY},
            json={
                "fix_id": "LOC-SOS-ESC",
                "device_id": DEMO_DEVICE_ID,
                "latitude": 10.774500,
                "longitude": 106.661500,
                "timestamp": now.isoformat(),
                "accuracy_m": 5.0,
                "battery": 85.0,
                "sos": False,
            },
        ).status_code
        == 200
    )

    sos_resp = client.post(
        f"/api/v1/devices/{DEMO_DEVICE_ID}/sos",
        headers={"X-Device-Key": DEMO_DEVICE_KEY},
        json={"fix_id": "NOACK-1"},
    )
    assert sos_resp.status_code == 201
    original_id = sos_resp.json()["event_id"]
    assert original_id == f"sos-{DEMO_DEVICE_ID}-NOACK-1"

    # Before timeout (10s < 15s): no escalation yet
    client.app.state.services.safety.check_once(now=now + timedelta(seconds=10))
    alerts_before = client.get(f"/api/v1/devices/{DEMO_DEVICE_ID}/alerts", headers=owner).json()
    assert not any(a["event_id"].startswith("sos-escalated-") for a in alerts_before)

    # After timeout (>= 15s) without ACK: triggers Mock SMS Fallback & exactly 1 escalated SOS alert
    with caplog.at_level(logging.WARNING, logger="app.safety.monitor"):
        client.app.state.services.safety.check_once(now=now + timedelta(seconds=16))
        # Repeat tick must not duplicate or raise ValueError
        client.app.state.services.safety.check_once(now=now + timedelta(seconds=25))

    assert "[SOS_WATCHDOG][MOCK_SMS_FALLBACK]" in caplog.text
    assert "+84901234567" in caplog.text
    assert "(10.774500, 106.661500)" in caplog.text

    alerts_after = client.get(f"/api/v1/devices/{DEMO_DEVICE_ID}/alerts", headers=owner).json()
    escalated = [a for a in alerts_after if a["event_id"] == f"sos-escalated-{original_id}"]
    assert len(escalated) == 1
    assert escalated[0]["event_type"] == "SOS"
    assert escalated[0]["severity"] == "CRITICAL"
    assert "SOS ESCALATED" in escalated[0]["message"]
    assert "+84901234567" in escalated[0]["message"]
    assert "(10.774500, 106.661500)" in escalated[0]["message"]
