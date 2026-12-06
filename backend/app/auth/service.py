"""Guardian authentication and device-access authorization."""

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.auth.security import verify_password
from app.models.device import Device
from app.models.guardian import Guardian, GuardianDevice


class InvalidCredentialsError(ValueError):
    """The supplied email or password did not match a guardian account."""


class DeviceAccessDeniedError(PermissionError):
    """The guardian has no access link to the requested device."""


class GuardianService:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def authenticate(self, email: str, password: str) -> Guardian:
        """Return the matching guardian, or raise InvalidCredentialsError."""
        with self._sessions() as session:
            guardian = session.scalar(select(Guardian).where(Guardian.email == email))
            if guardian is None or not verify_password(password, guardian.password_hash):
                raise InvalidCredentialsError("Invalid email or password.")
            session.expunge(guardian)
            return guardian

    def authorize_device(self, guardian_id: str, device_id: str) -> None:
        """Raise DeviceAccessDeniedError unless a GuardianDevice link exists."""
        with self._sessions() as session:
            link = session.get(GuardianDevice, (guardian_id, device_id))
            if link is None:
                raise DeviceAccessDeniedError("This guardian has no access to that device.")

    def list_devices(self, guardian_id: str) -> tuple[Device, ...]:
        """List the devices linked to a guardian, ordered by device ID."""
        with self._sessions() as session:
            query = (
                select(Device).join(GuardianDevice, GuardianDevice.device_id == Device.id)
                .where(GuardianDevice.guardian_id == guardian_id).order_by(Device.id)
            )
            devices = session.scalars(query).all()
            for device in devices:
                session.expunge(device)
            return tuple(devices)
