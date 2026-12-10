from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

from app.core.config import Settings
from app.database.base import Base
from app.database.connection import create_database
from app.models.device import Device
from app.models.device_credential import DeviceCredential
from app.models.guardian import Guardian, GuardianDevice
from app.models.safe_zone import SafeZone

_TABLES = [
    Device.__table__,
    SafeZone.__table__,
    Guardian.__table__,
    GuardianDevice.__table__,
    DeviceCredential.__table__,
]


def initialize_database(engine: Engine) -> None:
    Base.metadata.create_all(engine, tables=_TABLES)
    _migrate_guardian_device_role(engine)


def _migrate_guardian_device_role(engine: Engine) -> None:
    columns = {column["name"] for column in inspect(engine).get_columns(GuardianDevice.__tablename__)}
    if "role" in columns:
        return
    with engine.begin() as connection:
        connection.execute(
            text("ALTER TABLE guardian_devices ADD COLUMN role VARCHAR(16) NOT NULL DEFAULT 'owner'")
        )


def main() -> None:
    engine, _ = create_database(Settings().database_url)
    try:
        initialize_database(engine)
        print("CLMS database initialized.")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
