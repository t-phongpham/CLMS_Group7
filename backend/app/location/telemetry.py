from dataclasses import dataclass
from datetime import UTC, datetime
from threading import Lock

from app.schemas.location import LocationFix


@dataclass(frozen=True)
class LatestFix:
    fix: LocationFix
    received_at: datetime


class TelemetryService:
    def __init__(self) -> None:
        self._latest: dict[str, LatestFix] = {}
        self._lock = Lock()

    def record(self, fix: LocationFix, received_at: datetime | None = None) -> LatestFix:
        with self._lock:
            current = self._latest.get(fix.device_id)
            if current is not None and current.fix.timestamp >= fix.timestamp:
                return current
            latest = LatestFix(fix, received_at if received_at is not None else datetime.now(UTC))
            self._latest[fix.device_id] = latest
            return latest

    def get(self, device_id: str) -> LatestFix | None:
        with self._lock:
            return self._latest.get(device_id)

    def all_latest(self) -> dict[str, LatestFix]:
        with self._lock:
            return dict(self._latest)
