"""Reusable data contract field types."""

from datetime import UTC, datetime
from typing import Annotated

from pydantic import AfterValidator, AwareDatetime, BeforeValidator, Field, StringConstraints


def reject_boolean(value: object) -> object:
    if isinstance(value, bool):
        raise ValueError("A measurement must be numeric.")
    return value


def parse_timestamp(value: object) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        return datetime.fromisoformat(value)
    raise ValueError("Use an ISO 8601 timestamp or a timezone-aware datetime.")


def normalize_utc(value: datetime) -> datetime:
    try:
        return value.astimezone(UTC)
    except OverflowError as error:
        raise ValueError("The timestamp is outside the supported UTC range.") from error


NonEmptyString = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Latitude = Annotated[float, BeforeValidator(reject_boolean), Field(ge=-90, le=90, allow_inf_nan=False)]
Longitude = Annotated[float, BeforeValidator(reject_boolean), Field(ge=-180, le=180, allow_inf_nan=False)]
NonNegativeMeters = Annotated[float, BeforeValidator(reject_boolean), Field(ge=0, allow_inf_nan=False)]
RadiusMeters = Annotated[float, BeforeValidator(reject_boolean), Field(gt=0, allow_inf_nan=False)]
BatteryPercent = Annotated[float, BeforeValidator(reject_boolean), Field(ge=0, le=100, allow_inf_nan=False)]
UTCTimestamp = Annotated[
    AwareDatetime, BeforeValidator(parse_timestamp), AfterValidator(normalize_utc)
]
