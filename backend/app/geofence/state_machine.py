"""Keep confirmed and pending geofence states per device and zone."""

from dataclasses import dataclass
from datetime import datetime
from threading import RLock

from app.core.config import Settings
from app.schemas.processing import (
    Classification,
    ConfirmedState,
    GeofenceEvaluation,
    GeofenceStatus,
    ObservationQuality,
)


@dataclass
class ZoneState:
    """Track one zone's confirmation evidence under the shared state lock."""

    confirmed: ConfirmedState = ConfirmedState.UNKNOWN
    pending: ConfirmedState | None = None
    pending_count: int = 0
    first_pending_fix_at: datetime | None = None
    pending_fix_at: datetime | None = None
    last_processed_at: datetime | None = None
    quality: ObservationQuality | None = None
    evaluation: GeofenceEvaluation | None = None

    def _clear_pending(self) -> None:
        self.pending = None
        self.pending_count = 0
        self.first_pending_fix_at = None
        self.pending_fix_at = None

    def observe(
        self,
        evaluation: GeofenceEvaluation | None,
        quality: ObservationQuality,
        timestamp: datetime | None,
        now: datetime,
        settings: Settings,
    ) -> bool:
        """Update the observation and report a transition from a known state."""
        self.quality = quality
        self.evaluation = evaluation
        if timestamp is not None:
            self.last_processed_at = timestamp

        if evaluation is None or evaluation.classification == Classification.UNCERTAIN:
            self._clear_pending()
            return False
        if timestamp is None:
            raise ValueError("A geofence classification requires a fix timestamp.")

        candidate = ConfirmedState(evaluation.classification.value)
        if candidate == self.confirmed:
            self._clear_pending()
            return False

        if self.pending_fix_at is not None and self.first_pending_fix_at is not None:
            gap = (timestamp - self.pending_fix_at).total_seconds()
            oldest_age = (now - self.first_pending_fix_at).total_seconds()
            if gap > settings.max_fix_gap_seconds or oldest_age > settings.max_fix_age_seconds:
                self._clear_pending()
        if candidate != self.pending:
            self._clear_pending()
            self.pending = candidate
            self.first_pending_fix_at = timestamp

        self.pending_count += 1
        self.pending_fix_at = timestamp
        if self.pending_count < settings.geofence_confirmation_fixes:
            return False

        was_known = self.confirmed != ConfirmedState.UNKNOWN
        self.confirmed = candidate
        self._clear_pending()
        return was_known

    def snapshot(self, device_id: str, zone_id: str) -> GeofenceStatus:
        """Return an immutable status, including the most recent observation."""
        return GeofenceStatus(
            device_id=device_id,
            zone_id=zone_id,
            confirmed_state=self.confirmed,
            pending_state=self.pending,
            pending_count=self.pending_count,
            pending_fix_at=self.pending_fix_at,
            last_processed_at=self.last_processed_at,
            observation_quality=self.quality,
            evaluation=self.evaluation,
        )


class GeofenceStates:
    """Share a lock across location processing and Safe Zone changes."""

    def __init__(self) -> None:
        self.lock = RLock()
        self._zones: dict[tuple[str, str], ZoneState] = {}

    def for_observation(self, device_id: str, zone_id: str) -> ZoneState:
        key = (device_id, zone_id)
        state = self._zones.get(key)
        if state is None:
            state = self._zones[key] = ZoneState()
        return state

    def status(self, device_id: str, zone_id: str) -> GeofenceStatus:
        state = self._zones.get((device_id, zone_id))
        return (state if state is not None else ZoneState()).snapshot(device_id, zone_id)

    def clear(self, device_id: str, zone_id: str) -> None:
        self._zones.pop((device_id, zone_id), None)
