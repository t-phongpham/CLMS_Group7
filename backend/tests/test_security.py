from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text

from app.auth.throttle import LoginThrottle
from app.core.config import Settings
from app.database.connection import create_database
from app.database.init_db import initialize_database
from app.location.telemetry import TelemetryService
from app.main import create_app
from app.models.device import Device, DeviceType
from app.schemas.location import LocationFix
from conftest import INSIDE_LATITUDE, OUTSIDE_LATITUDE
from scripts.seed_data import (
    DEMO_DEVICE_ID,
    DEMO_DEVICE_KEY,
    DEMO_GUARDIAN_EMAIL,
    DEMO_GUARDIAN_PASSWORD,
    DEMO_VIEWER_EMAIL,
    DEMO_VIEWER_PASSWORD,
    DEMO_ZONE_ID,
    seed_demo,
)


def _client(tmp_path: Path, **overrides: object) -> Iterator[TestClient]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    options = {"device_ingest_secret": "test-secret", "login_max_attempts": 3, **overrides}
    config = Settings(_env_file=None, database_url=f"sqlite:///{(tmp_path / 'security.db').as_posix()}", **options)
    app = create_app(config)
    with TestClient(app) as test_client:
        seed_demo(app.state.sessions)
        yield test_client


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    yield from _client(tmp_path)


def _auth(client: TestClient, email: str = DEMO_GUARDIAN_EMAIL, password: str = DEMO_GUARDIAN_PASSWORD) -> dict:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _fix(fix_id: str, seconds_ago: float, latitude: float = INSIDE_LATITUDE, **overrides: object) -> dict:
    return {
        "fix_id": fix_id,
        "device_id": DEMO_DEVICE_ID,
        "latitude": latitude,
        "longitude": 106.6600,
        "timestamp": (datetime.now(UTC) - timedelta(seconds=seconds_ago)).isoformat(),
        "accuracy_m": 5,
        "battery": 80,
        "sos": False,
        **overrides,
    }


def _ingest(client: TestClient, payload: dict, key: str = DEMO_DEVICE_KEY):
    return client.post(
        f"/api/v1/devices/{payload['device_id']}/locations", headers={"X-Device-Key": key}, json=payload
    )


def _generate_exit_alert(client: TestClient) -> None:
    for index, (latitude, seconds_ago) in enumerate(
        [(INSIDE_LATITUDE, 8), (INSIDE_LATITUDE, 6), (OUTSIDE_LATITUDE, 4), (OUTSIDE_LATITUDE, 2)]
    ):
        assert _ingest(client, _fix(f"G{index}", seconds_ago, latitude)).status_code == 200


def test_device_key_is_accepted_and_bound_to_its_device(client: TestClient):
    assert _ingest(client, _fix("K1", 5)).json()["status"] == "ACCEPTED"
    assert _ingest(client, _fix("K2", 4), key="wrong-key").status_code == 401

    app = client.app
    with app.state.sessions.begin() as session:
        session.add(Device(id="D002", name="Second Phone", device_type=DeviceType.SMARTPHONE))
    other_key = app.state.services.device_keys.issue("D002")
    assert _ingest(client, _fix("K3", 3), key=other_key).status_code == 401
    assert _ingest(client, _fix("K4", 3, device_id="D002"), key=other_key).status_code == 200


def test_rotating_a_device_key_revokes_the_previous_key(client: TestClient):
    new_key = client.app.state.services.device_keys.issue(DEMO_DEVICE_ID)
    assert _ingest(client, _fix("R1", 5)).status_code == 401
    assert _ingest(client, _fix("R2", 4), key=new_key).status_code == 200


def test_shared_secret_remains_a_fallback_and_can_be_disabled(tmp_path: Path):
    payload = _fix("S1", 5)
    url = f"/api/v1/devices/{DEMO_DEVICE_ID}/locations"
    for test_client in _client(tmp_path / "enabled"):
        assert test_client.post(url, headers={"X-Device-Secret": "test-secret"}, json=payload).status_code == 200
        assert test_client.post(url, json=payload).status_code == 401
    for test_client in _client(tmp_path / "disabled", device_ingest_secret=""):
        assert test_client.post(url, headers={"X-Device-Secret": ""}, json=payload).status_code == 401


def test_ingestion_maps_processing_status_to_http_codes(client: TestClient):
    accepted = _ingest(client, _fix("C1", 10))
    assert accepted.status_code == 200 and accepted.json()["status"] == "ACCEPTED"

    duplicate = _ingest(client, _fix("C1", 10))
    assert duplicate.status_code == 200 and duplicate.json()["status"] == "DUPLICATE"

    invalid = _ingest(client, _fix("C2", 8, latitude=999))
    assert invalid.status_code == 422 and invalid.json()["status"] == "INVALID"
    assert invalid.json()["validation_errors"][0]["field"] == "latitude"

    future = _ingest(client, _fix("C3", -5))
    assert future.status_code == 422 and future.json()["status"] == "FUTURE"

    older = _ingest(client, _fix("C4", 3600))
    assert older.status_code == 422 and older.json()["status"] == "OUT_OF_ORDER"

    mismatch = client.post(
        f"/api/v1/devices/{DEMO_DEVICE_ID}/locations",
        headers={"X-Device-Key": DEMO_DEVICE_KEY},
        json=_fix("C5", 2, device_id="OTHER"),
    )
    assert mismatch.status_code == 422


def test_viewer_can_read_and_acknowledge_but_cannot_change_zones(client: TestClient):
    _generate_exit_alert(client)
    viewer = _auth(client, DEMO_VIEWER_EMAIL, DEMO_VIEWER_PASSWORD)

    devices = client.get("/api/v1/me/devices", headers=viewer).json()
    assert [(device["id"], device["role"]) for device in devices] == [(DEMO_DEVICE_ID, "viewer")]
    assert client.get(f"/api/v1/devices/{DEMO_DEVICE_ID}/status", headers=viewer).json()["role"] == "viewer"
    assert client.get(f"/api/v1/devices/{DEMO_DEVICE_ID}/safe-zones", headers=viewer).status_code == 200

    zone = {
        "device_id": DEMO_DEVICE_ID, "name": "Park",
        "center_latitude": 10.78, "center_longitude": 106.7, "radius_m": 50,
    }
    base = f"/api/v1/devices/{DEMO_DEVICE_ID}/safe-zones"
    assert client.post(base, headers=viewer, json=zone).status_code == 403
    assert client.patch(f"{base}/{DEMO_ZONE_ID}", headers=viewer, json={"radius_m": 10}).status_code == 403
    assert client.delete(f"{base}/{DEMO_ZONE_ID}", headers=viewer).status_code == 403

    alert = client.get(f"/api/v1/devices/{DEMO_DEVICE_ID}/alerts", headers=viewer).json()[0]
    acknowledged = client.post(
        f"/api/v1/devices/{DEMO_DEVICE_ID}/alerts/{alert['event_id']}/acknowledgment", headers=viewer
    )
    assert acknowledged.status_code == 200


def test_alerts_report_acknowledgment_state(client: TestClient):
    _generate_exit_alert(client)
    owner = _auth(client)
    url = f"/api/v1/devices/{DEMO_DEVICE_ID}/alerts"

    alerts = client.get(url, headers=owner).json()
    assert [(alert["event_type"], alert["acknowledged"]) for alert in alerts] == [("GEOFENCE_EXIT", False)]
    event_id = alerts[0]["event_id"]

    first = client.post(f"{url}/{event_id}/acknowledgment", headers=owner).json()
    again = client.post(f"{url}/{event_id}/acknowledgment", headers=owner).json()
    assert first == again

    acknowledged = client.get(url, headers=owner).json()[0]
    assert acknowledged["acknowledged"] is True and acknowledged["acknowledged_at"] == first["acknowledged_at"]
    assert client.get(url, headers=owner, params={"unacknowledged_only": True}).json() == []
    assert client.post(f"{url}/missing/acknowledgment", headers=owner).status_code == 404


def test_status_includes_zone_names_and_latest_fix(client: TestClient):
    owner = _auth(client)
    url = f"/api/v1/devices/{DEMO_DEVICE_ID}/status"
    before = client.get(url, headers=owner).json()
    assert before["last_fix"] is None and before["role"] == "owner"
    assert before["zones"][0]["zone_name"] == "School" and before["zones"][0]["radius_m"] == 100

    _ingest(client, _fix("L1", 6, battery=64))
    _ingest(client, _fix("L2", 3, latitude=999))
    status = client.get(url, headers=owner).json()
    assert status["last_fix"]["fix_id"] == "L1" and status["last_fix"]["battery"] == 64
    assert status["server_time"] is not None


def test_profile_and_missing_token(client: TestClient):
    owner = _auth(client)
    profile = client.get("/api/v1/me", headers=owner).json()
    assert profile["email"] == DEMO_GUARDIAN_EMAIL and "password_hash" not in profile
    missing = client.get("/api/v1/me")
    assert missing.status_code == 401 and missing.headers["www-authenticate"] == "Bearer"
    assert client.get("/api/v1/me", headers={"Authorization": "Bearer not-a-token"}).status_code == 401


def test_login_is_case_insensitive_and_locks_after_repeated_failures(client: TestClient):
    _auth(client, DEMO_GUARDIAN_EMAIL.upper())
    for _ in range(3):
        wrong = client.post("/api/v1/auth/login", json={"email": DEMO_GUARDIAN_EMAIL, "password": "nope"})
        assert wrong.status_code == 401
    locked = client.post(
        "/api/v1/auth/login", json={"email": DEMO_GUARDIAN_EMAIL, "password": DEMO_GUARDIAN_PASSWORD}
    )
    assert locked.status_code == 429 and int(locked.headers["retry-after"]) > 0
    _auth(client, DEMO_VIEWER_EMAIL, DEMO_VIEWER_PASSWORD)


def test_login_throttle_unlocks_after_the_lockout_period():
    now = [0.0]
    throttle = LoginThrottle(max_attempts=2, lockout_seconds=60, clock=lambda: now[0])
    throttle.record_failure("a")
    assert throttle.retry_after("a") == 0
    throttle.record_failure("a")
    assert throttle.retry_after("a") == 60
    now[0] = 61
    assert throttle.retry_after("a") == 0
    throttle.record_failure("a")
    throttle.reset("a")
    throttle.record_failure("a")
    assert throttle.retry_after("a") == 0


def test_telemetry_keeps_the_newest_measurement():
    telemetry = TelemetryService()
    base = datetime(2026, 12, 1, 10, tzinfo=UTC)
    newer = LocationFix(fix_id="B", device_id="D", latitude=1, longitude=1, timestamp=base + timedelta(seconds=5))
    older = LocationFix(fix_id="A", device_id="D", latitude=2, longitude=2, timestamp=base)
    telemetry.record(newer)
    telemetry.record(older)
    assert telemetry.get("D").fix.fix_id == "B" and telemetry.get("missing") is None


def test_security_headers_are_set(client: TestClient):
    response = client.get("/health")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    api = client.get("/api/v1/me")
    assert api.headers["cache-control"] == "no-store"
    assert client.get("/").status_code == 200


def test_initialize_database_adds_role_to_existing_links(tmp_path: Path):
    engine, _ = create_database(f"sqlite:///{(tmp_path / 'legacy.db').as_posix()}")
    try:
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE guardian_devices (guardian_id VARCHAR, device_id VARCHAR)"))
            connection.execute(text("INSERT INTO guardian_devices VALUES ('g', 'd')"))
        initialize_database(engine)
        columns = {column["name"] for column in inspect(engine).get_columns("guardian_devices")}
        assert "role" in columns
        with engine.connect() as connection:
            assert connection.execute(text("SELECT role FROM guardian_devices")).scalar_one() == "owner"
        initialize_database(engine)
    finally:
        engine.dispose()
