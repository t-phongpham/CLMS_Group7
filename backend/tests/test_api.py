"""End-to-end HTTP walkthrough of the S4 guardian API."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from scripts.seed_data import DEMO_DEVICE_ID, DEMO_GUARDIAN_EMAIL, DEMO_GUARDIAN_PASSWORD, seed_demo


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    database_url = f"sqlite:///{(tmp_path / 'api.db').as_posix()}"
    config = Settings(_env_file=None, database_url=database_url, device_ingest_secret="test-secret")
    app = create_app(config)
    with TestClient(app) as test_client:
        seed_demo(app.state.sessions)
        yield test_client


def _login(client: TestClient) -> str:
    response = client.post(
        "/api/v1/auth/login", json={"email": DEMO_GUARDIAN_EMAIL, "password": DEMO_GUARDIAN_PASSWORD}
    )
    assert response.status_code == 200
    return response.json()["access_token"]


def test_login_rejects_bad_credentials(client: TestClient):
    response = client.post("/api/v1/auth/login", json={"email": DEMO_GUARDIAN_EMAIL, "password": "wrong"})
    assert response.status_code == 401


def test_guardian_walkthrough(client: TestClient):
    token = _login(client)
    headers = {"Authorization": f"Bearer {token}"}

    devices = client.get("/api/v1/me/devices", headers=headers)
    assert devices.status_code == 200
    assert [device["id"] for device in devices.json()] == [DEMO_DEVICE_ID]

    status_response = client.get(f"/api/v1/devices/{DEMO_DEVICE_ID}/status", headers=headers)
    assert status_response.status_code == 200
    assert status_response.json()["device"]["id"] == DEMO_DEVICE_ID
    assert len(status_response.json()["zones"]) == 1

    created = client.post(
        f"/api/v1/devices/{DEMO_DEVICE_ID}/safe-zones", headers=headers,
        json={
            "device_id": DEMO_DEVICE_ID, "name": "Home", "center_latitude": 10.78,
            "center_longitude": 106.70, "radius_m": 150,
        },
    )
    assert created.status_code == 201
    zone_id = created.json()["id"]

    zones = client.get(f"/api/v1/devices/{DEMO_DEVICE_ID}/safe-zones", headers=headers)
    assert {zone["id"] for zone in zones.json()} >= {zone_id}

    patched = client.patch(
        f"/api/v1/devices/{DEMO_DEVICE_ID}/safe-zones/{zone_id}", headers=headers, json={"radius_m": 200}
    )
    assert patched.status_code == 200 and patched.json()["radius_m"] == 200

    deleted = client.delete(f"/api/v1/devices/{DEMO_DEVICE_ID}/safe-zones/{zone_id}", headers=headers)
    assert deleted.status_code == 204

    ingested = client.post(
        f"/api/v1/devices/{DEMO_DEVICE_ID}/locations",
        headers={"X-Device-Secret": "test-secret"},
        json={
            "fix_id": "T001", "device_id": DEMO_DEVICE_ID, "latitude": 10.7701,
            "longitude": 106.6600, "timestamp": datetime.now(UTC).isoformat(), "accuracy_m": 5,
        },
    )
    assert ingested.status_code == 200 and ingested.json()["status"] == "ACCEPTED"

    alerts = client.get(f"/api/v1/devices/{DEMO_DEVICE_ID}/alerts", headers=headers)
    assert alerts.status_code == 200


def test_status_requires_authorization_for_unlinked_device(client: TestClient):
    token = _login(client)
    response = client.get("/api/v1/devices/unknown-device/status", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 403


def test_status_requires_a_bearer_token(client: TestClient):
    response = client.get(f"/api/v1/devices/{DEMO_DEVICE_ID}/status")
    assert response.status_code in (401, 403)


def test_location_ingestion_rejects_wrong_device_secret(client: TestClient):
    response = client.post(
        f"/api/v1/devices/{DEMO_DEVICE_ID}/locations",
        headers={"X-Device-Secret": "wrong-secret"},
        json={"fix_id": "T002", "device_id": DEMO_DEVICE_ID},
    )
    assert response.status_code == 401
