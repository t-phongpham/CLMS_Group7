from argparse import ArgumentParser

from app.auth.device_keys import DeviceKeyService
from app.core.config import Settings
from app.database.connection import create_database
from app.database.init_db import initialize_database
from app.safe_zones.service import DeviceNotFoundError


def main() -> int:
    parser = ArgumentParser(description="Issue or rotate the ingestion key of one device.")
    parser.add_argument("device_id")
    args = parser.parse_args()
    engine, sessions = create_database(Settings().database_url)
    try:
        initialize_database(engine)
        try:
            key = DeviceKeyService(sessions).issue(args.device_id)
        except DeviceNotFoundError:
            print(f"Device {args.device_id} does not exist.")
            return 1
        print(f"New X-Device-Key for {args.device_id}: {key}")
        print("The previous key for this device no longer works. Store this key now; it is not shown again.")
        return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
