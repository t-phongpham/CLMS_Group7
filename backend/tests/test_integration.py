"""FastAPI boot, shared alert service, and complete CSV replay."""

import asyncio
from datetime import timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import inspect

from app.core.config import Settings
from app.main import create_app
from app.schemas.alert import AlertEvent, AlertType, Severity
from app.schemas.processing import ConfirmedState, FixStatus
from conftest import START, location_payload
from scripts.replay_mock_data import DEFAULT_CSV, replay_csv
from scripts.seed_data import DEMO_DEVICE_ID, DEMO_ZONE_ID


def test_fastapi_health_docs_and_database_startup(tmp_path):
    config = Settings(_env_file=None, database_url=f"sqlite:///{(tmp_path / 'api.db').as_posix()}")
    app = create_app(config)
    async def exercise_app():
        async with app.router.lifespan_context(app):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
                response = await client.get("/health")
                assert response.status_code == 200
                assert response.json() == {"status": "ok"}
                docs = await client.get("/docs")
                assert docs.status_code == 200 and "Swagger UI" in docs.text
                openapi = await client.get("/openapi.json")
                assert "/health" in openapi.json()["paths"]
                assert "/api/v1/auth/login" in openapi.json()["paths"]
            with app.state.sessions() as session:
                tables = set(inspect(session.get_bind()).get_table_names())
                assert {"devices", "safe_zones", "guardians", "guardian_devices"} <= tables

    asyncio.run(exercise_app())


def test_complete_csv_yields_two_events_and_replay_retries_are_deduplicated(backend):
    locations = backend.services.locations
    results = list(replay_csv(DEFAULT_CSV, locations, start_at=START))
    assert [result.fix_id for result in results] == [f"F{i:03}" for i in range(1, 8)]
    assert all(result.status == FixStatus.ACCEPTED for result in results)
    assert [(result.zones[0].confirmed_state, result.zones[0].pending_count) for result in results] == [
        (ConfirmedState.UNKNOWN, 1),
        (ConfirmedState.INSIDE, 0),
        (ConfirmedState.INSIDE, 1),
        (ConfirmedState.OUTSIDE, 0),
        (ConfirmedState.OUTSIDE, 0),
        (ConfirmedState.OUTSIDE, 1),
        (ConfirmedState.INSIDE, 0),
    ]
    assert [(result.fix_id, event.event_type) for result in results for event in result.events] == [
        ("F004", AlertType.GEOFENCE_EXIT),
        ("F007", AlertType.GEOFENCE_ENTER),
    ]
    stored = backend.services.alerts.get_alerts(device_id=DEMO_DEVICE_ID)
    assert len(stored) == len({event.event_id for event in stored}) == 2
    resent = list(replay_csv(DEFAULT_CSV, locations, start_at=START))
    assert all(result.duplicate and not result.events for result in resent)
    assert backend.services.alerts.get_alerts() == stored


def test_shared_alert_service_reuses_event_on_retry(backend):
    alerts = backend.services.alerts
    event = AlertEvent(
        event_type=AlertType.SOS, device_id=DEMO_DEVICE_ID, severity=Severity.CRITICAL,
        message="SOS test event.", timestamp=START
    )
    assert alerts.publish_alert(event) == event
    assert alerts.publish_alert(event.model_copy()) == event
    assert alerts.get_alerts(device_id=DEMO_DEVICE_ID, event_type=AlertType.SOS) == (event,)
    assert alerts.get_alerts(device_id="unrelated") == ()
    with pytest.raises(ValueError, match="already in use"):
        alerts.publish_alert(event.model_copy(update={"message": "Conflicting event."}))


def test_fix_cursor_applies_without_zones(backend):
    backend.services.safe_zones.delete_safe_zone(DEMO_ZONE_ID)
    locations = backend.services.locations
    fix = location_payload("no-zones", 0)
    original = locations.process_location(fix, now=START)
    assert original.accepted and original.refreshes_location and original.zones == ()
    duplicate = locations.process_location(fix, now=START + timedelta(seconds=1))
    assert duplicate.status == FixStatus.DUPLICATE and not duplicate.refreshes_location
