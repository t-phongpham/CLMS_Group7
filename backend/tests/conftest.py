"""Isolated S2 database and deterministic GPS fixtures."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.database.connection import create_database
from app.database.init_db import initialize_database
from app.schemas.processing import ProcessingResult
from app.services import BackendServices, create_services
from scripts.seed_data import DEMO_DEVICE_ID, seed_demo

START = datetime(2026, 12, 1, 10, tzinfo=UTC)
INSIDE_LATITUDE = 10.7701
OUTSIDE_LATITUDE = 10.7720
BOUNDARY_LATITUDE = 10.7709


def location_payload(fix_id: str = "T001", offset: float = 0, **overrides: object) -> dict[str, object]:
    return {
        "fix_id": fix_id,
        "device_id": DEMO_DEVICE_ID,
        "latitude": INSIDE_LATITUDE,
        "longitude": 106.6600,
        "timestamp": START + timedelta(seconds=offset),
        "accuracy_m": 5,
        **overrides,
    }


@dataclass
class Backend:
    settings: Settings
    sessions: sessionmaker[Session]
    services: BackendServices

    def submit(
        self, fix_id: str, offset: float, *, now_offset: float | None = None, **overrides: object
    ) -> ProcessingResult:
        now = START + timedelta(seconds=offset if now_offset is None else now_offset)
        return self.services.locations.process_location(location_payload(fix_id, offset, **overrides), now=now)


@pytest.fixture
def backend(tmp_path: Path) -> Iterator[Backend]:
    database_url = f"sqlite:///{(tmp_path / 'tests.db').as_posix()}"
    settings = Settings(
        _env_file=None,
        database_url=database_url,
        geofence_confirmation_fixes=2,
        max_fix_gap_seconds=30,
        max_fix_age_seconds=60,
        max_location_accuracy_meters=50,
    )
    engine, sessions = create_database(settings.database_url)
    try:
        initialize_database(engine)
        seed_demo(sessions)
        yield Backend(settings, sessions, create_services(sessions, settings))
    finally:
        engine.dispose()
