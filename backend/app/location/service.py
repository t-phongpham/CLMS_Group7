"""Process normalized fixes, update live geofence state, and publish transitions."""

from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy.orm import Session, sessionmaker

from app.alerts.service import AlertService
from app.core.config import Settings
from app.geofence.evaluator import evaluate_geofence, get_observation_quality
from app.geofence.state_machine import GeofenceStates
from app.location.validator import LocationPayload, LocationValidation, validate_location
from app.models.device import Device
from app.safe_zones import repository
from app.schemas.alert import AlertEvent, AlertType, Severity
from app.schemas.processing import ConfirmedState, FixStatus, GeofenceStatus, ObservationQuality, ProcessingResult


_REJECTION_REASONS = {
    FixStatus.INVALID: "The location fix failed schema validation.",
    FixStatus.DUPLICATE: "This fix ID was already processed for this device.",
    FixStatus.OUT_OF_ORDER: "The measurement timestamp must be later than the last processed fix.",
    FixStatus.STALE: "The fix exceeds the maximum location age.",
    FixStatus.FUTURE: "The measurement timestamp is later than the processing clock.",
    FixStatus.UNKNOWN_DEVICE: "The device does not exist.",
    FixStatus.INACTIVE_DEVICE: "The device is inactive.",
}

_REJECTED_QUALITIES = {
    FixStatus.INVALID: ObservationQuality.INVALID,
    FixStatus.STALE: ObservationQuality.STALE,
    FixStatus.FUTURE: ObservationQuality.FUTURE,
}


@dataclass
class _DeviceCursor:
    latest: datetime | None = None
    seen_fix_ids: set[str] = field(default_factory=set)


class LocationService:
    def __init__(
        self, sessions: sessionmaker[Session], settings: Settings, states: GeofenceStates, alerts: AlertService
    ) -> None:
        self._sessions = sessions
        self._settings = settings
        self._states = states
        self._alerts = alerts
        self._devices: dict[str, _DeviceCursor] = {}

    def process_location(self, payload: LocationPayload, *, now: datetime | None = None) -> ProcessingResult:
        """Process a fix for an active device using UTC, or an injected replay/test clock."""
        with self._states.lock, self._sessions() as session:
            clock_time = now if now is not None else datetime.now(UTC)
            validation = validate_location(
                payload, now=clock_time, max_fix_age_seconds=self._settings.max_fix_age_seconds
            )
            device_id = validation.device_id
            if device_id is None:
                return self._result(validation, FixStatus.INVALID)
            device = session.get(Device, device_id)
            if device is None:
                return self._result(validation, FixStatus.UNKNOWN_DEVICE)
            if not device.is_active:
                return self._result(validation, FixStatus.INACTIVE_DEVICE)

            cursor = self._devices.setdefault(device_id, _DeviceCursor())
            fix_id, timestamp = validation.fix_id, validation.timestamp
            if fix_id is not None and fix_id in cursor.seen_fix_ids:
                return self._result(validation, FixStatus.DUPLICATE)
            if timestamp is not None and cursor.latest is not None and timestamp <= cursor.latest:
                return self._result(validation, FixStatus.OUT_OF_ORDER)

            zones = repository.list_safe_zones(session, device_id, active_only=True)
            ordered_at = None
            if fix_id is not None:
                cursor.seen_fix_ids.add(fix_id)
                if timestamp is not None and timestamp <= clock_time:
                    cursor.latest = ordered_at = timestamp

            fix = validation.fix if validation.status == FixStatus.ACCEPTED else None
            quality = (
                get_observation_quality(fix, self._settings)
                if fix is not None else _REJECTED_QUALITIES[validation.status]
            )
            statuses, events = [], []
            for zone in zones:
                evaluation = evaluate_geofence(fix, zone, self._settings) if fix is not None else None
                state = self._states.for_observation(device_id, zone.id)
                transitioned = state.observe(evaluation, quality, ordered_at, clock_time, self._settings)
                statuses.append(state.snapshot(device_id, zone.id))
                if transitioned and fix is not None:
                    outside = state.confirmed == ConfirmedState.OUTSIDE
                    action = "left" if outside else "entered"
                    event = AlertEvent(
                        event_type=AlertType.GEOFENCE_EXIT if outside else AlertType.GEOFENCE_ENTER,
                        device_id=device_id,
                        zone_id=zone.id,
                        zone_name=zone.name,
                        severity=Severity.WARNING if outside else Severity.INFO,
                        message=f"Child device has {action} the {zone.name} Safe Zone.",
                        timestamp=fix.timestamp,
                    )
                    events.append(self._alerts.publish_alert(event))

            return self._result(validation, validation.status, quality, tuple(statuses), tuple(events))

    def get_geofence_status(self, device_id: str, zone_id: str) -> GeofenceStatus | None:
        """Return live status for an active matching device and zone, if one exists."""
        with self._states.lock, self._sessions() as session:
            zone = repository.get_safe_zone(session, zone_id)
            if zone is None or zone.device_id != device_id or not zone.is_active:
                return None
            device = session.get(Device, device_id)
            if device is None or not device.is_active:
                return None
            return self._states.status(device_id, zone_id)

    @staticmethod
    def _result(
        validation: LocationValidation,
        status: FixStatus,
        quality: ObservationQuality | None = None,
        zones: tuple[GeofenceStatus, ...] = (),
        events: tuple[AlertEvent, ...] = (),
    ) -> ProcessingResult:
        accepted = status == FixStatus.ACCEPTED
        return ProcessingResult(
            status=status,
            accepted=accepted,
            duplicate=status == FixStatus.DUPLICATE,
            refreshes_location=accepted,
            device_id=validation.device_id,
            fix_id=validation.fix_id,
            fix_timestamp=validation.timestamp,
            rejection_reason=_REJECTION_REASONS.get(status),
            validation_errors=validation.errors if status == FixStatus.INVALID else (),
            observation_quality=quality,
            zones=zones,
            events=events,
        )
