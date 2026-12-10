from threading import RLock

from app.schemas.alert import AlertEvent, AlertType


class AlertService:

    def __init__(self) -> None:
        self._events: dict[str, AlertEvent] = {}
        self._lock = RLock()

    def publish_alert(self, event: AlertEvent) -> AlertEvent:
        with self._lock:
            existing = self._events.setdefault(event.event_id, event)
            if existing != event:
                raise ValueError("The event ID is already in use for a different event.")
            return existing

    def get_alerts(
        self, *, device_id: str | None = None, event_type: AlertType | None = None
    ) -> tuple[AlertEvent, ...]:
        with self._lock:
            return tuple(
                event for event in self._events.values()
                if (device_id is None or event.device_id == device_id)
                and (event_type is None or event.event_type == event_type)
            )
