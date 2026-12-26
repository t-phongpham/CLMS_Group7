import asyncio
from datetime import UTC, datetime
from threading import RLock

from app.alerts.service import AlertService
from app.core.config import Settings
from app.location.telemetry import TelemetryService
from app.schemas.alert import AlertEvent, AlertType, Severity
from app.schemas.location import LocationFix


class SafetyMonitor:
    def __init__(
        self, telemetry: TelemetryService, alerts: AlertService, settings: Settings
    ) -> None:
        self._telemetry = telemetry
        self._alerts = alerts
        self._settings = settings
        self._lock = RLock()
        self._published_ids: set[str] = set()
        self._low_battery_active: set[str] = set()

    def _publish_once(self, event: AlertEvent) -> AlertEvent | None:
        with self._lock:
            if event.event_id in self._published_ids:
                return None
            published = self._alerts.publish_alert(event)
            self._published_ids.add(event.event_id)
            return published

    def check_once(self, now: datetime | None = None) -> tuple[AlertEvent, ...]:
        clock_time = now.astimezone(UTC) if now is not None else datetime.now(UTC)
        emitted: list[AlertEvent] = []

        for device_id, latest in self._telemetry.all_latest().items():
            fix = latest.fix
            elapsed_s = max(
                (clock_time - latest.received_at).total_seconds(),
                (clock_time - fix.timestamp).total_seconds(),
            )
            pos_text = f"({fix.latitude:.6f}, {fix.longitude:.6f})"
            acc_text = (
                f"±{fix.accuracy_m:.1f}m"
                if fix.accuracy_m is not None
                else "unknown accuracy"
            )

            if elapsed_s >= self._settings.stale_location_seconds:
                stale_id = f"stale-{device_id}-{fix.fix_id}"
                with self._lock:
                    already_published = stale_id in self._published_ids
                if not already_published:
                    published = self._publish_once(
                        AlertEvent(
                            event_id=stale_id,
                            event_type=AlertType.STALE_LOCATION,
                            device_id=device_id,
                            severity=Severity.WARNING,
                            message=(
                                f"No fresh location for {int(elapsed_s)}s "
                                f"(last position {pos_text}, accuracy {acc_text}). "
                                "Geofence status unverified."
                            ),
                            timestamp=clock_time,
                        )
                    )
                    if published is not None:
                        emitted.append(published)

            if elapsed_s >= self._settings.device_offline_seconds:
                offline_id = f"offline-{device_id}-{fix.fix_id}"
                with self._lock:
                    already_published = offline_id in self._published_ids
                if not already_published:
                    published = self._publish_once(
                        AlertEvent(
                            event_id=offline_id,
                            event_type=AlertType.DEVICE_OFFLINE,
                            device_id=device_id,
                            severity=Severity.CRITICAL,
                            message=(
                                f"Device {device_id} appears offline after {int(elapsed_s)}s without signal "
                                f"(last position {pos_text}, accuracy {acc_text}). "
                                "Geofence status unverified."
                            ),
                            timestamp=clock_time,
                        )
                    )
                    if published is not None:
                        emitted.append(published)

        return tuple(emitted)

    def on_location_ingested(self, fix: LocationFix) -> tuple[AlertEvent, ...]:
        emitted: list[AlertEvent] = []
        if fix.battery is None:
            return ()

        with self._lock:
            if fix.battery <= self._settings.low_battery_threshold:
                if fix.device_id not in self._low_battery_active:
                    event_id = f"low-battery-{fix.device_id}-{fix.fix_id}"
                    published = self._publish_once(
                        AlertEvent(
                            event_id=event_id,
                            event_type=AlertType.LOW_BATTERY,
                            device_id=fix.device_id,
                            severity=Severity.WARNING,
                            message=(
                                f"Device {fix.device_id} battery is low "
                                f"({fix.battery:.0f}% <= {self._settings.low_battery_threshold:.0f}%)."
                            ),
                            timestamp=fix.timestamp,
                        )
                    )
                    if published is not None:
                        emitted.append(published)
                    self._low_battery_active.add(fix.device_id)
            elif fix.battery >= self._settings.low_battery_recovery_threshold:
                self._low_battery_active.discard(fix.device_id)

        return tuple(emitted)

    async def run_forever(self) -> None:
        while True:
            await asyncio.sleep(self._settings.safety_monitor_interval_seconds)
            self.check_once()
