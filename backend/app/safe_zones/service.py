"""Safe Zone transactions and geofence state invalidation."""

from sqlalchemy.orm import Session, sessionmaker

from app.geofence.state_machine import GeofenceStates
from app.models.device import Device
from app.models.safe_zone import SafeZone
from app.safe_zones import repository
from app.schemas.safe_zone import SafeZoneCreate, SafeZoneRead, SafeZoneUpdate


class DeviceNotFoundError(LookupError):
    """The supplied device ID does not exist."""


class SafeZoneNotFoundError(LookupError):
    """The supplied Safe Zone ID does not exist."""


class SafeZoneService:
    def __init__(self, sessions: sessionmaker[Session], states: GeofenceStates) -> None:
        self._sessions = sessions
        self._states = states

    def create_safe_zone(self, data: SafeZoneCreate) -> SafeZoneRead:
        """Create a circular zone for an existing device."""
        with self._states.lock, self._sessions.begin() as session:
            if session.get(Device, data.device_id) is None:
                raise DeviceNotFoundError(data.device_id)
            zone = SafeZone(**data.model_dump())
            session.add(zone)
            session.flush()
            return SafeZoneRead.model_validate(zone)

    def get_safe_zone(self, zone_id: str) -> SafeZoneRead:
        """Read a zone by ID, including inactive zones."""
        with self._states.lock, self._sessions() as session:
            return SafeZoneRead.model_validate(self._require_zone(session, zone_id))

    def get_safe_zones(self, device_id: str, *, active_only: bool = False) -> tuple[SafeZoneRead, ...]:
        """List zones for a device by zone ID."""
        with self._states.lock, self._sessions() as session:
            return tuple(
                SafeZoneRead.model_validate(zone)
                for zone in repository.list_safe_zones(session, device_id, active_only=active_only)
            )

    def update_safe_zone(self, zone_id: str, data: SafeZoneUpdate) -> SafeZoneRead:
        """Patch a zone and reset state only after a successful commit."""
        with self._states.lock:
            with self._sessions.begin() as session:
                zone = self._require_zone(session, zone_id)
                changes = {
                    field: value for field, value in data.model_dump(exclude_unset=True).items()
                    if getattr(zone, field) != value
                }
                for field, value in changes.items():
                    setattr(zone, field, value)
                session.flush()
                result = SafeZoneRead.model_validate(zone)
            if changes:
                self._states.clear(result.device_id, result.id)
            return result

    def delete_safe_zone(self, zone_id: str) -> None:
        """Delete a zone and clear its live state after committing."""
        with self._states.lock:
            with self._sessions.begin() as session:
                zone = self._require_zone(session, zone_id)
                device_id = zone.device_id
                session.delete(zone)
            self._states.clear(device_id, zone_id)

    @staticmethod
    def _require_zone(session: Session, zone_id: str) -> SafeZone:
        zone = repository.get_safe_zone(session, zone_id)
        if zone is None:
            raise SafeZoneNotFoundError(zone_id)
        return zone
