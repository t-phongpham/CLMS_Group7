"""Compose one shared instance of the S2 services per backend process."""

from dataclasses import dataclass

from sqlalchemy.orm import Session, sessionmaker

from app.alerts.acknowledgments import AcknowledgmentService
from app.alerts.service import AlertService
from app.auth.service import GuardianService
from app.core.config import Settings
from app.geofence.state_machine import GeofenceStates
from app.location.service import LocationService
from app.safe_zones.service import SafeZoneService


@dataclass(frozen=True)
class BackendServices:
    locations: LocationService
    safe_zones: SafeZoneService
    alerts: AlertService
    guardians: GuardianService
    acknowledgments: AcknowledgmentService


def create_services(sessions: sessionmaker[Session], settings: Settings) -> BackendServices:
    """Wire services to the same database, event sink, and geofence state."""
    states = GeofenceStates()
    alerts = AlertService()
    return BackendServices(
        LocationService(sessions, settings, states, alerts),
        SafeZoneService(sessions, states),
        alerts,
        GuardianService(sessions),
        AcknowledgmentService(),
    )
