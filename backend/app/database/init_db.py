"""Create the MVP schema on a fresh SQLite database."""

from sqlalchemy.engine import Engine

from app.core.config import Settings
from app.database.base import Base
from app.database.connection import create_database
from app.models.device import Device
from app.models.guardian import Guardian, GuardianDevice
from app.models.safe_zone import SafeZone


def initialize_database(engine: Engine) -> None:
    """Create missing S2/S4 tables without altering existing tables."""
    tables = [Device.__table__, SafeZone.__table__, Guardian.__table__, GuardianDevice.__table__]
    Base.metadata.create_all(engine, tables=tables)


def main() -> None:
    engine, _ = create_database(Settings().database_url)
    try:
        initialize_database(engine)
        print("CLMS database initialized.")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
