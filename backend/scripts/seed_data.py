from sqlalchemy.orm import Session, sessionmaker

from app.auth.security import hash_device_key, hash_password
from app.core.config import Settings
from app.database.connection import create_database
from app.database.init_db import initialize_database
from app.models.device import Device, DeviceType
from app.models.device_credential import DeviceCredential
from app.models.guardian import Guardian, GuardianDevice, GuardianRole
from app.models.safe_zone import SafeZone

DEMO_DEVICE_ID = "D001"
DEMO_DEVICE_KEY = "clms-demo-d001-device-key"
DEMO_ZONE_ID = "af4f2274-bb93-4b93-9cc2-73b9ff945bfc"
DEMO_GUARDIAN_ID = "7c6f2a9e-5a2e-4a7a-9a0a-1a7d9b5c2b11"
DEMO_GUARDIAN_EMAIL = "parent@demo.com"
DEMO_GUARDIAN_PASSWORD = "Demo1234!"
DEMO_VIEWER_ID = "3f1d8b6e-2c4a-4e8f-9b7d-5a6c1e2f3d40"
DEMO_VIEWER_EMAIL = "viewer@demo.com"
DEMO_VIEWER_PASSWORD = "Viewer1234!"
CAMPUS_ZONE_ID = "e2b7c9d4-1f3a-4c5e-8a6b-9d0e1f2a3b4c"


def _ensure_guardian(
    session: Session, guardian_id: str, email: str, password: str, name: str, role: GuardianRole
) -> None:
    if session.get(Guardian, guardian_id) is None:
        session.add(Guardian(id=guardian_id, email=email, password_hash=hash_password(password), name=name))
        session.flush()
    if session.get(GuardianDevice, (guardian_id, DEMO_DEVICE_ID)) is None:
        session.add(GuardianDevice(guardian_id=guardian_id, device_id=DEMO_DEVICE_ID, role=role))


def seed_demo(sessions: sessionmaker[Session]) -> None:
    with sessions.begin() as session:
        if session.get(Device, DEMO_DEVICE_ID) is None:
            session.add(Device(id=DEMO_DEVICE_ID, name="Demo Smartphone", device_type=DeviceType.SMARTPHONE))
            session.flush()
        if session.get(SafeZone, DEMO_ZONE_ID) is None:
            session.add(SafeZone(
                id=DEMO_ZONE_ID,
                device_id=DEMO_DEVICE_ID,
                name="School",
                center_latitude=10.7700,
                center_longitude=106.6600,
                radius_m=100,
            ))
        if session.get(DeviceCredential, DEMO_DEVICE_ID) is None:
            session.add(DeviceCredential(device_id=DEMO_DEVICE_ID, key_hash=hash_device_key(DEMO_DEVICE_KEY)))
        _ensure_guardian(
            session, DEMO_GUARDIAN_ID, DEMO_GUARDIAN_EMAIL, DEMO_GUARDIAN_PASSWORD,
            "Demo Guardian", GuardianRole.OWNER,
        )
        _ensure_guardian(
            session, DEMO_VIEWER_ID, DEMO_VIEWER_EMAIL, DEMO_VIEWER_PASSWORD,
            "Demo Viewer", GuardianRole.VIEWER,
        )


def seed_campus_zone(sessions: sessionmaker[Session]) -> None:
    with sessions.begin() as session:
        if session.get(SafeZone, CAMPUS_ZONE_ID) is None:
            session.add(SafeZone(
                id=CAMPUS_ZONE_ID,
                device_id=DEMO_DEVICE_ID,
                name="HCMUT Campus",
                center_latitude=10.7730,
                center_longitude=106.6590,
                radius_m=200,
            ))


def main() -> None:
    engine, sessions = create_database(Settings().database_url)
    try:
        initialize_database(engine)
        seed_demo(sessions)
        seed_campus_zone(sessions)
        print(f"Demo device {DEMO_DEVICE_ID} with School and HCMUT Campus Safe Zones.")
        print(f"Owner guardian:  {DEMO_GUARDIAN_EMAIL} / {DEMO_GUARDIAN_PASSWORD}")
        print(f"Viewer guardian: {DEMO_VIEWER_EMAIL} / {DEMO_VIEWER_PASSWORD}")
        print(f"Device key for X-Device-Key: {DEMO_DEVICE_KEY}")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
