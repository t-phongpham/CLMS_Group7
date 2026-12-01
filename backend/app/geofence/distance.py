"""Spherical GPS distance in meters."""

from math import asin, cos, radians, remainder, sin, sqrt

EARTH_RADIUS_M = 6_371_000


def haversine_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return the great-circle distance between two valid coordinates."""
    first_latitude = radians(lat1)
    second_latitude = radians(lat2)
    delta_latitude = second_latitude - first_latitude
    delta_longitude = radians(remainder(lon2 - lon1, 360))
    haversine = (
        sin(delta_latitude / 2) ** 2
        + cos(first_latitude) * cos(second_latitude) * sin(delta_longitude / 2) ** 2
    )
    return 2 * EARTH_RADIUS_M * asin(sqrt(min(1.0, max(0.0, haversine))))
