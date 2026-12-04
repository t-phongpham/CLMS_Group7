"""Create a repeatable demo device and School Safe Zone."""

from sqlalchemy.orm import Session, sessionmaker

from app.auth.security import hash_password
from app.core.config import Settings
from app.database.connection import create_database
from app.database.init_db import initialize_database
from app.models.device import Device, DeviceType
from app.models.guardian import Guardian, GuardianDevice
from app.models.safe_zone import SafeZone

DEMO_DEVICE_ID = "D001"
DEMO_ZONE_ID = "af4f2274-bb93-4b93-9cc2-73b9ff945bfc"
DEMO_GUARDIAN_ID = "7c6f2a9e-5a2e-4a7a-9a0a-1a7d9b5c2b11"
DEMO_GUARDIAN_EMAIL = "parent@demo.com"
DEMO_GUARDIAN_PASSWORD = "Demo1234!"


def seed_demo(sessions: sessionmaker[Session]) -> None:
    """Insert missing demo records while preserving existing records."""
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
        if session.get(Guardian, DEMO_GUARDIAN_ID) is None:
            session.add(Guardian(
                id=DEMO_GUARDIAN_ID,
                email=DEMO_GUARDIAN_EMAIL,
                password_hash=hash_password(DEMO_GUARDIAN_PASSWORD),
                name="Demo Guardian",
            ))
            session.flush()
        if session.get(GuardianDevice, (DEMO_GUARDIAN_ID, DEMO_DEVICE_ID)) is None:
            session.add(GuardianDevice(guardian_id=DEMO_GUARDIAN_ID, device_id=DEMO_DEVICE_ID))


def main() -> None:
    engine, sessions = create_database(Settings().database_url)
    try:
        initialize_database(engine)
        seed_demo(sessions)
        print(
            f"Demo data ready: device {DEMO_DEVICE_ID}, School Safe Zone {DEMO_ZONE_ID}, "
            f"guardian {DEMO_GUARDIAN_EMAIL} / {DEMO_GUARDIAN_PASSWORD}."
        )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
