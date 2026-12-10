from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.auth.security import verify_password
from app.models.device import Device
from app.models.guardian import Guardian, GuardianDevice, GuardianRole


class InvalidCredentialsError(ValueError):
    pass


class DeviceAccessDeniedError(PermissionError):
    pass


class GuardianService:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def authenticate(self, email: str, password: str) -> Guardian:
        with self._sessions() as session:
            query = select(Guardian).where(func.lower(Guardian.email) == email.strip().lower())
            guardian = session.scalar(query)
            if guardian is None or not verify_password(password, guardian.password_hash):
                raise InvalidCredentialsError("Invalid email or password.")
            session.expunge(guardian)
            return guardian

    def get_guardian(self, guardian_id: str) -> Guardian | None:
        with self._sessions() as session:
            guardian = session.get(Guardian, guardian_id)
            if guardian is not None:
                session.expunge(guardian)
            return guardian

    def authorize_device(self, guardian_id: str, device_id: str) -> GuardianRole:
        with self._sessions() as session:
            link = session.get(GuardianDevice, (guardian_id, device_id))
            if link is None:
                raise DeviceAccessDeniedError("This guardian has no access to that device.")
            return GuardianRole(link.role)

    def list_devices(self, guardian_id: str) -> tuple[Device, ...]:
        return tuple(device for device, _ in self.list_device_access(guardian_id))

    def list_device_access(self, guardian_id: str) -> tuple[tuple[Device, GuardianRole], ...]:
        with self._sessions() as session:
            query = (
                select(Device, GuardianDevice.role)
                .join(GuardianDevice, GuardianDevice.device_id == Device.id)
                .where(GuardianDevice.guardian_id == guardian_id)
                .order_by(Device.id)
            )
            rows = session.execute(query).all()
            for device, _ in rows:
                session.expunge(device)
            return tuple((device, GuardianRole(role)) for device, role in rows)
