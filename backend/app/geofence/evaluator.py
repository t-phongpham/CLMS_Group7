"""Classify a GPS observation using its reported accuracy radius."""

from app.core.config import Settings
from app.geofence.distance import haversine_distance
from app.models.safe_zone import SafeZone
from app.schemas.location import LocationFix
from app.schemas.processing import Classification, GeofenceEvaluation, ObservationQuality
from app.schemas.safe_zone import SafeZoneRead


def get_observation_quality(fix: LocationFix, settings: Settings) -> ObservationQuality:
    """Describe the quality of a structurally valid, timely fix."""
    if fix.accuracy_m is None:
        return ObservationQuality.MISSING_ACCURACY
    if fix.accuracy_m > settings.max_location_accuracy_meters:
        return ObservationQuality.POOR_ACCURACY
    return ObservationQuality.USABLE


def evaluate_geofence(
    fix: LocationFix, zone: SafeZone | SafeZoneRead, settings: Settings
) -> GeofenceEvaluation:
    """Evaluate the overlap of a fix's reported error radius and a circular zone."""
    distance = haversine_distance(
        fix.latitude, fix.longitude, zone.center_latitude, zone.center_longitude
    )
    accuracy = fix.accuracy_m
    classification = Classification.UNCERTAIN
    if accuracy is not None and get_observation_quality(fix, settings) == ObservationQuality.USABLE:
        if distance + accuracy <= zone.radius_m:
            classification = Classification.INSIDE
        elif distance - accuracy > zone.radius_m:
            classification = Classification.OUTSIDE
    return GeofenceEvaluation(classification=classification, distance_m=distance)
