from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import TypeVar

from pydantic import TypeAdapter, ValidationError

from app.schemas.common import NonEmptyString, UTCTimestamp
from app.schemas.location import LocationFix
from app.schemas.processing import FixStatus, ValidationIssue


LocationPayload = LocationFix | Mapping[str, object]

_Value = TypeVar("_Value")
_identifier = TypeAdapter(NonEmptyString)
_timestamp = TypeAdapter(UTCTimestamp)


@dataclass(frozen=True)
class LocationValidation:
    status: FixStatus
    device_id: str | None
    fix_id: str | None
    timestamp: datetime | None
    fix: LocationFix | None = None
    errors: tuple[ValidationIssue, ...] = ()


def _read_field(adapter: TypeAdapter[_Value], value: object) -> _Value | None:
    try:
        return adapter.validate_python(value)
    except ValidationError:
        return None


def validate_location(
    payload: LocationPayload, *, now: datetime, max_fix_age_seconds: float
) -> LocationValidation:
    clock_time = _timestamp.validate_python(now)
    try:
        fix = LocationFix.model_validate(payload)
    except ValidationError as error:
        source = payload if isinstance(payload, Mapping) else {}
        return LocationValidation(
            status=FixStatus.INVALID,
            device_id=_read_field(_identifier, source.get("device_id")),
            fix_id=_read_field(_identifier, source.get("fix_id")),
            timestamp=_read_field(_timestamp, source.get("timestamp")),
            errors=tuple(
                ValidationIssue(
                    field=".".join(map(str, issue["loc"])) or "payload", message=issue["msg"]
                )
                for issue in error.errors(include_url=False, include_context=False, include_input=False)
            ),
        )

    if fix.latitude == 0.0 and fix.longitude == 0.0:
        return LocationValidation(
            status=FixStatus.INVALID,
            device_id=fix.device_id,
            fix_id=fix.fix_id,
            timestamp=fix.timestamp,
            errors=(
                ValidationIssue(
                    field="latitude,longitude",
                    message="Null Island (0, 0) indicates GPS no-fix and is rejected.",
                ),
            ),
        )

    age = (clock_time - fix.timestamp).total_seconds()
    if age < 0:
        status = FixStatus.FUTURE
    elif age > max_fix_age_seconds:
        status = FixStatus.STALE
    else:
        status = FixStatus.ACCEPTED
    return LocationValidation(status, fix.device_id, fix.fix_id, fix.timestamp, fix)
