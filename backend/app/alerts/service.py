"""Session-local publishing and retrieval for backend modules."""

from threading import RLock

from app.schemas.alert import AlertEvent, AlertType


class AlertService:
    """Keep immutable events in publication order for one backend process."""

    def __init__(self) -> None:
        self._events: dict[str, AlertEvent] = {}
        self._lock = RLock()

    def publish_alert(self, event: AlertEvent) -> AlertEvent:
        """Accept identical retries using the same event ID."""
        with self._lock:
            existing = self._events.setdefault(event.event_id, event)
            if existing != event:
                raise ValueError("The event ID is already in use for a different event.")
            return existing

    def get_alerts(
        self, *, device_id: str | None = None, event_type: AlertType | None = None
    ) -> tuple[AlertEvent, ...]:
        """Return a snapshot, optionally filtered by device and type."""
        with self._lock:
            return tuple(
                event for event in self._events.values()
                if (device_id is None or event.device_id == device_id)
                and (event_type is None or event.event_type == event_type)
            )
