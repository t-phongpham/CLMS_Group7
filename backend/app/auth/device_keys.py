from datetime import UTC, datetime

from sqlalchemy.orm import Session, sessionmaker

from app.auth.security import generate_device_key, hash_device_key, verify_device_key
from app.models.device import Device
from app.models.device_credential import DeviceCredential
from app.safe_zones.service import DeviceNotFoundError


class DeviceKeyService:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def issue(self, device_id: str, key: str | None = None) -> str:
        new_key = key if key is not None else generate_device_key()
        with self._sessions.begin() as session:
            if session.get(Device, device_id) is None:
                raise DeviceNotFoundError(device_id)
            credential = session.get(DeviceCredential, device_id)
            if credential is None:
                session.add(DeviceCredential(device_id=device_id, key_hash=hash_device_key(new_key)))
            else:
                credential.key_hash = hash_device_key(new_key)
                credential.created_at = datetime.now(UTC)
        return new_key

    def verify(self, device_id: str, key: str) -> bool:
        with self._sessions() as session:
            credential = session.get(DeviceCredential, device_id)
            return credential is not None and verify_device_key(key, credential.key_hash)
