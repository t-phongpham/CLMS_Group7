"""Numerical checks for spherical distances."""

from math import isfinite, pi

import pytest

from app.geofence.distance import EARTH_RADIUS_M, haversine_distance


@pytest.mark.parametrize(("points", "expected"), [
    ((10.77, 106.66, 10.77, 106.66), 0),
    ((0, 0, 0, 1), 111_194.93),
    ((0, 0, 90, 0), pi * EARTH_RADIUS_M / 2),
    ((0, 180, 0, -180), 0),
    ((0, 179.9, 0, -179.9), 22_238.99),
    ((90, 180, -90, -180), pi * EARTH_RADIUS_M),
    ((0, 0, 0, 1e-12), 1.1119493e-7),
])
def test_distance(points, expected):
    assert haversine_distance(*points) == pytest.approx(expected, rel=1e-6)


def test_near_antipodal_distance_is_finite_and_symmetric():
    distance = haversine_distance(34.1, 37, -34.100000001, -143)
    assert isfinite(distance)
    assert distance == pytest.approx(haversine_distance(-34.100000001, -143, 34.1, 37))
