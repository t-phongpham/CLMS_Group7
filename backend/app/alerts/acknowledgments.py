from dataclasses import dataclass
from datetime import UTC, datetime
from threading import RLock


@dataclass(frozen=True)
class Acknowledgment:
    event_id: str
    guardian_id: str
    acknowledged_at: datetime


class AcknowledgmentService:
    def __init__(self) -> None:
        self._acknowledgments: dict[str, Acknowledgment] = {}
        self._lock = RLock()

    def acknowledge(self, event_id: str, guardian_id: str) -> Acknowledgment:
        with self._lock:
            return self._acknowledgments.setdefault(
                event_id, Acknowledgment(event_id, guardian_id, datetime.now(UTC))
            )

    def get(self, event_id: str) -> Acknowledgment | None:
        with self._lock:
            return self._acknowledgments.get(event_id)
