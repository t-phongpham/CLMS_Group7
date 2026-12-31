import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from threading import RLock
from uuid import uuid4

from app.alerts.acknowledgments import AcknowledgmentService
from app.alerts.service import AlertService
from app.core.config import Settings
from app.location.telemetry import TelemetryService
from app.schemas.alert import AlertEvent, AlertType, Severity
from app.schemas.location import LocationFix

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _PendingSOS:
    event_id: str
    device_id: str
    triggered_at: datetime
    coords_text: str


class SafetyMonitor:
    def __init__(
        self,
        telemetry: TelemetryService,
        alerts: AlertService,
        settings: Settings,
        acknowledgments: AcknowledgmentService | None = None,
    ) -> None:
        self._telemetry = telemetry
        self._alerts = alerts
        self._settings = settings
        self._acknowledgments = acknowledgments if acknowledgments is not None else AcknowledgmentService()
        self._lock = RLock()
        self._published_ids: set[str] = set()
        self._low_battery_active: set[str] = set()
        self._pending_sos: dict[str, _PendingSOS] = {}

    def _publish_once(self, event: AlertEvent) -> AlertEvent | None:
        with self._lock:
            if event.event_id in self._published_ids:
                return None
            published = self._alerts.publish_alert(event)
            self._published_ids.add(event.event_id)
            return published

    def trigger_sos(
        self,
        device_id: str,
        *,
        note: str | None = None,
        fix_id: str | None = None,
        now: datetime | None = None,
    ) -> AlertEvent:
        clock_time = now.astimezone(UTC) if now is not None else datetime.now(UTC)
        latest = self._telemetry.get(device_id)
        if latest is not None:
            coords_text = f"({latest.fix.latitude:.6f}, {latest.fix.longitude:.6f})"
        else:
            coords_text = "unknown coordinates"

        clean_fix_id = fix_id.strip() if isinstance(fix_id, str) and fix_id.strip() else None
        event_id = f"sos-{device_id}-{clean_fix_id}" if clean_fix_id else f"sos-{device_id}-{uuid4().hex[:10]}"

        clean_note = note.strip() if isinstance(note, str) and note.strip() else None
        message = f"EMERGENCY SOS triggered at {coords_text}!"
        if clean_note:
            message = f"{message} Note: {clean_note}"

        event = AlertEvent(
            event_id=event_id,
            event_type=AlertType.SOS,
            device_id=device_id,
            severity=Severity.CRITICAL,
            message=message,
            timestamp=clock_time,
        )
        with self._lock:
            published = self._publish_once(event)
            if published is not None:
                self._pending_sos[published.event_id] = _PendingSOS(
                    event_id=published.event_id,
                    device_id=device_id,
                    triggered_at=clock_time,
                    coords_text=coords_text,
                )
                return published
            existing = next(
                (
                    item
                    for item in self._alerts.get_alerts(device_id=device_id, event_type=AlertType.SOS)
                    if item.event_id == event_id
                ),
                event,
            )
            return existing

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

        with self._lock:
            pending_items = list(self._pending_sos.values())

        timeout = self._settings.sos_watchdog_timeout_seconds
        fallback_phone = self._settings.sos_fallback_phone

        for pending in pending_items:
            if self._acknowledgments.get(pending.event_id) is not None:
                with self._lock:
                    removed = self._pending_sos.pop(pending.event_id, None)
                if removed is not None:
                    logger.info(
                        "[SOS_WATCHDOG] SOS event %s acknowledged by guardian. Escalation cancelled.",
                        pending.event_id,
                    )
                continue

            elapsed_sos = (clock_time - pending.triggered_at).total_seconds()
            if elapsed_sos >= timeout:
                escalated_id = f"sos-escalated-{pending.event_id}"
                with self._lock:
                    if pending.event_id not in self._pending_sos:
                        continue
                    self._pending_sos.pop(pending.event_id, None)
                    published = self._publish_once(
                        AlertEvent(
                            event_id=escalated_id,
                            event_type=AlertType.SOS,
                            device_id=pending.device_id,
                            severity=Severity.CRITICAL,
                            message=(
                                f"SOS ESCALATED (Unacknowledged > {int(timeout)}s): "
                                f"Mock SMS fallback sent to {fallback_phone}. "
                                f"Last coords: {pending.coords_text}"
                            ),
                            timestamp=clock_time,
                        )
                    )
                if published is not None:
                    logger.warning(
                        "[SOS_WATCHDOG][MOCK_SMS_FALLBACK] Unacknowledged SOS %s for %s after %ss -> "
                        "Simulated SMS sent to %s with last known coordinates %s",
                        pending.event_id,
                        pending.device_id,
                        int(elapsed_sos),
                        fallback_phone,
                        pending.coords_text,
                    )
                    emitted.append(published)

        return tuple(emitted)

    def on_location_ingested(
        self, fix: LocationFix, *, now: datetime | None = None
    ) -> tuple[AlertEvent, ...]:
        emitted: list[AlertEvent] = []
        clock_time = now.astimezone(UTC) if now is not None else datetime.now(UTC)

        with self._lock:
            if fix.sos is True:
                coords_text = f"({fix.latitude:.6f}, {fix.longitude:.6f})"
                sos_event = AlertEvent(
                    event_id=f"sos-{fix.device_id}-{fix.fix_id}",
                    event_type=AlertType.SOS,
                    device_id=fix.device_id,
                    severity=Severity.CRITICAL,
                    message=f"EMERGENCY SOS triggered at {coords_text}!",
                    timestamp=fix.timestamp,
                )
                published_sos = self._publish_once(sos_event)
                if published_sos is not None:
                    self._pending_sos[published_sos.event_id] = _PendingSOS(
                        event_id=published_sos.event_id,
                        device_id=fix.device_id,
                        triggered_at=clock_time,
                        coords_text=coords_text,
                    )
                    emitted.append(published_sos)

            if fix.battery is not None:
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
