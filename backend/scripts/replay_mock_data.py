"""Replay simulated CSV observations directly through the S2 location service."""

from argparse import ArgumentParser
from collections.abc import Iterator
from csv import DictReader
from datetime import UTC, datetime, timedelta
from math import isfinite
from pathlib import Path
from time import monotonic, sleep

from app.core.config import Settings
from app.database.connection import create_database
from app.database.init_db import initialize_database
from app.location.service import LocationService
from app.schemas.processing import ProcessingResult
from app.services import create_services
from scripts.seed_data import seed_demo

DEFAULT_CSV = Path(__file__).resolve().parents[2] / "data" / "mock_locations.csv"
_FIX_COLUMNS = ("fix_id", "device_id", "latitude", "longitude")
_OPTIONAL_COLUMNS = ("accuracy_m", "battery", "sos")


def replay_csv(
    path: Path, locations: LocationService, *, start_at: datetime, real_time: bool = False
) -> Iterator[ProcessingResult]:
    """Translate simulated offsets into GPS timestamps with a controllable clock."""
    if start_at.utcoffset() is None:
        raise ValueError("Replay start time must have a timezone.")
    base = start_at.astimezone(UTC)
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = DictReader(source)
        required = {*_FIX_COLUMNS, "time_offset_s"}
        if not required.issubset(reader.fieldnames or ()):
            raise ValueError("Replay CSV is missing one or more required columns.")
        started = monotonic()
        previous = 0.0
        for row in reader:
            try:
                offset = float(row["time_offset_s"] or "")
            except ValueError as error:
                raise ValueError(f"Invalid time_offset_s on CSV line {reader.line_num}.") from error
            if not isfinite(offset) or offset < previous:
                raise ValueError(f"CSV line {reader.line_num} requires a finite, non-decreasing offset.")
            previous = offset
            timestamp = base + timedelta(seconds=offset)
            if real_time:
                delay = offset - (monotonic() - started)
                if delay > 0:
                    sleep(delay)
                now = base + timedelta(seconds=max(offset, monotonic() - started))
            else:
                now = timestamp
            payload = {column: row[column] for column in _FIX_COLUMNS}
            payload.update({column: row.get(column) or None for column in _OPTIONAL_COLUMNS})
            yield locations.process_location({**payload, "timestamp": timestamp}, now=now)


def _print_result(result: ProcessingResult) -> None:
    print(f"{result.fix_id} {result.status} observation={result.observation_quality}", flush=True)
    for zone in result.zones:
        classification = zone.evaluation.classification if zone.evaluation is not None else "-"
        print(
            f"  evaluation={classification} confirmed={zone.confirmed_state} "
            f"pending={zone.pending_state or '-'} count={zone.pending_count}",
            flush=True,
        )
    for event in result.events:
        print(f"  {event.event_type} {event.model_dump_json()}", flush=True)


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--real-time", action="store_true", help="Wait according to simulated offsets.")
    args = parser.parse_args()
    settings = Settings(database_url="sqlite:///:memory:")
    engine, sessions = create_database(settings.database_url)
    try:
        initialize_database(engine)
        seed_demo(sessions)
        services = create_services(sessions, settings)
        for result in replay_csv(args.csv, services.locations, start_at=datetime.now(UTC), real_time=args.real_time):
            _print_result(result)
        print(f"Total events: {len(services.alerts.get_alerts())}")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
