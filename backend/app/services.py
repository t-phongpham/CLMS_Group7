from dataclasses import dataclass

from sqlalchemy.orm import Session, sessionmaker

from app.alerts.acknowledgments import AcknowledgmentService
from app.alerts.service import AlertService
from app.auth.device_keys import DeviceKeyService
from app.auth.service import GuardianService
from app.auth.throttle import LoginThrottle
from app.core.config import Settings
from app.geofence.state_machine import GeofenceStates
from app.location.service import LocationService
from app.location.telemetry import TelemetryService
from app.safe_zones.service import SafeZoneService
from app.safety.monitor import SafetyMonitor


@dataclass(frozen=True)
class BackendServices:
    locations: LocationService
    safe_zones: SafeZoneService
    alerts: AlertService
    guardians: GuardianService
    acknowledgments: AcknowledgmentService
    device_keys: DeviceKeyService
    telemetry: TelemetryService
    login_throttle: LoginThrottle
    safety: SafetyMonitor


def create_services(sessions: sessionmaker[Session], settings: Settings) -> BackendServices:
    states = GeofenceStates()
    alerts = AlertService()
    acknowledgments = AcknowledgmentService()
    telemetry = TelemetryService()
    return BackendServices(
        locations=LocationService(sessions, settings, states, alerts),
        safe_zones=SafeZoneService(sessions, states),
        alerts=alerts,
        guardians=GuardianService(sessions),
        acknowledgments=acknowledgments,
        device_keys=DeviceKeyService(sessions),
        telemetry=telemetry,
        login_throttle=LoginThrottle(settings.login_max_attempts, settings.login_lockout_seconds),
        safety=SafetyMonitor(telemetry, alerts, settings, acknowledgments),
    )
