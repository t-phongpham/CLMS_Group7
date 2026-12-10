# CLMS backend contract

## Architecture and ownership

CLMS uses a single FastAPI application with shared Python services. Each application process owns one `BackendServices` instance. Location processing and Safe Zone mutations share a lock so a fix uses one committed definition of each zone.

```mermaid
flowchart LR
    Intake["S1 adapter or S4 authenticated ingestion"] --> Location["Location service"]
    Replay["S2 simulated CSV replay"] --> Location
    Location --> State["In-memory geofence state"]
    Location --> Database["SQLite devices and Safe Zones"]
    Location --> Alerts["In-memory alert service"]
    S4["S4 Safe Zone API"] --> Zones["Safe Zone service"]
    Zones --> Database
    Zones --> State
    Location --> S5["S5 freshness and safety logic"]
    S5 --> Alerts
```

| Module | Responsibility |
| --- | --- |
| S1 | Collect Arduino Cloud GPS observations or simulate them, then adapt source records to `LocationFix`. |
| S2 | Maintain the backend foundation, validate fixes, manage circular Safe Zones, confirm transitions, and publish geofence alerts. |
| S3 | Display guardian status and popups using S4's authorized API. |
| S4 | Own device authentication, user authentication, authorization, REST routes, and alert acknowledgment. |
| S5 | Own stale and offline monitoring, uncertainty warnings, battery or SOS handling, and integration and demo scenarios. |

The running backend exposes `GET /health` and FastAPI's documentation routes. The health check reports process liveness. Database initialization runs before application startup completes.

## Normalized location fix

```json
{
  "fix_id": "F001",
  "device_id": "D001",
  "latitude": 10.7701,
  "longitude": 106.6600,
  "timestamp": "2026-12-01T10:00:00Z",
  "accuracy_m": 5.0,
  "battery": 100,
  "sos": false
}
```

| Field | Presence | Contract |
| --- | --- | --- |
| `fix_id` | Required | Nonempty string, case-sensitive after whitespace trimming. Assign one stable ID per measurement per device and reuse it on retries. |
| `device_id` | Required | Nonempty string, case-sensitive after whitespace trimming. Match the registered device ID. |
| `latitude` | Required | Finite number between -90 and 90 inclusive. |
| `longitude` | Required | Finite number between -180 and 180 inclusive. |
| `timestamp` | Required | Original GPS measurement time, as an ISO 8601 value with an offset or a timezone-aware Python `datetime`. S2 converts it to UTC. |
| `accuracy_m` | Optional, nullable | Finite nonnegative reported GPS accuracy radius in meters. Missing accuracy remains null. |
| `battery` | Optional, nullable | Finite percentage between 0 and 100 inclusive. |
| `sos` | Optional, nullable | Boolean when supplied by the source. |

Pass only normalized fields. The adapter owns field names, unit conversions, and mapping the original device identity. Preserve measurement timestamps on real records. Receipt time and measurement time may differ, and S5 can track them independently. Send measurements in strictly increasing timestamp order for each device. Coordinate S1 sampling cadence and clock synchronization with S4 and S5.

### Simulated CSV

```csv
fix_id,device_id,time_offset_s,latitude,longitude,accuracy_m,battery,sos
F001,D001,0,10.7701,106.6600,5,100,0
```

The development adapter uses finite, nonnegative, non-decreasing `time_offset_s` values. Each row becomes a fix whose timestamp is replay start time plus its offset. Use increasing offsets within each device stream to satisfy the engine's ordering rule. Blank or omitted optional columns become null. SOS uses `0` or `1` in the sample. All sample values are simulated. A real Arduino export can use a different column layout, with its original measurement timestamp mapped to `timestamp` by S1.

## Safe Zone contract

| Field | Contract |
| --- | --- |
| `id` | Read-only UUID string. |
| `device_id` | Registered device ID, set on creation. A device may have several zones. |
| `name` | Nonempty string. |
| `center_latitude`, `center_longitude` | Finite coordinates with the same ranges as a location fix. |
| `radius_m` | Finite positive radius in meters. |
| `is_active` | Boolean, defaults to true. Disabled zones are excluded from evaluation. |
| `created_at`, `updated_at` | Read-only, timezone-aware UTC timestamps. |

Use `SafeZoneCreate` to create a zone and `SafeZoneUpdate` to patch the editable fields. Omit fields that should retain their values. Null patch values are rejected. An effective edit, including a rename or activation change, clears the zone's pending and confirmed state after commit. Deletion clears that zone's state after commit. S4 must use the service for writes so these state changes take effect.

## Geofence and processing contract

Haversine returns the spherical distance `d` in meters. For zone radius `r` and usable reported accuracy `a`, classification is `INSIDE` when `d + a <= r`, `OUTSIDE` when `d - a > r`, and `UNCERTAIN` otherwise. Missing or excessive accuracy also yields `UNCERTAIN`. Reported accuracy estimates GPS error. An evaluation gives evidence about the device's position with that estimate.

Each active device and zone pair starts at `UNKNOWN`. Consecutive qualifying classifications establish the initial state silently. After initialization, a confirmed change to `OUTSIDE` publishes `GEOFENCE_EXIT`, and a confirmed change to `INSIDE` publishes `GEOFENCE_ENTER`. Uncertain or rejected observations in the current stream clear pending evidence and preserve the last confirmed state. Duplicate and out-of-order arrivals leave the live snapshot intact. Gaps above the configured threshold and evidence that has aged beyond the freshness threshold restart confirmation.

### ProcessingResult

| Field | Contract |
| --- | --- |
| `status` | `ACCEPTED`, `INVALID`, `DUPLICATE`, `OUT_OF_ORDER`, `STALE`, `FUTURE`, `UNKNOWN_DEVICE`, or `INACTIVE_DEVICE`. |
| `accepted`, `duplicate`, `refreshes_location` | Booleans. `refreshes_location` is true for `ACCEPTED` and directs S5 to use the measurement timestamp. |
| `device_id`, `fix_id`, `fix_timestamp` | Recovered IDs and UTC measurement timestamp, or null when unavailable. |
| `rejection_reason`, `validation_errors` | Optional reason string and a sequence of `{field, message}` objects for schema failures. `status` is the stable discriminator. |
| `observation_quality` | `USABLE`, `MISSING_ACCURACY`, `POOR_ACCURACY`, `INVALID`, `STALE`, `FUTURE`, or null when the arrival did not update an observation. |
| `zones` | A sequence of active-zone snapshots affected by this call. Duplicate and out-of-order arrivals return an empty sequence. |
| `events` | A sequence containing only events generated by this call. |

Each `GeofenceStatus` contains the device and zone IDs, the last `confirmed_state`, `pending_state`, `pending_count`, `pending_fix_at`, `last_processed_at`, `observation_quality`, and an optional `evaluation` containing `classification` and `distance_m`. The last processed time is an ordered measurement watermark for that zone. It can advance on invalid or stale input with recoverable IDs and a timestamp. Callers should keep the latest accepted timestamp separately. A newly created active zone returns `UNKNOWN` with no evaluation, and an absent, inactive, or mismatched device and zone returns `None`.

A recognized active device is required for mutation. Processed fix IDs are scoped to that device and include invalid or future arrivals that affected its observations. Known IDs are ignored on retry. An unseen timestamp at or before the device watermark is classified as `OUT_OF_ORDER`, regardless of its age or payload validity. A unique invalid observation with an identifiable active device clears pending state. Missing identifiers or unusable timestamps cannot advance the watermark. Future timestamps yield `FUTURE` for schema-valid input and cannot advance the watermark.

## Alert event contract

| Field | Contract |
| --- | --- |
| `event_id` | Unique string, defaults to UUIDv4. Reuse the same ID when retrying publication of the same event. |
| `event_type` | `GEOFENCE_EXIT`, `GEOFENCE_ENTER`, `DEVICE_OFFLINE`, `STALE_LOCATION`, `LOCATION_UNCERTAIN`, `LOW_BATTERY`, or `SOS`. S2 produces the two geofence types. |
| `device_id` | Registered device ID. |
| `zone_id`, `zone_name` | Required for geofence events, nullable for other events. |
| `severity` | `INFO`, `WARNING`, or `CRITICAL`. S2 uses `WARNING` for exits and `INFO` for entries. |
| `message` | Human-readable description. |
| `timestamp` | Timezone-aware UTC timestamp. Geofence events use the confirming GPS fix's measurement time. |

The alert service stores an event once per ID, returns the existing event for an identical retry, and raises `ValueError` if the same ID carries different content. Geofence processing also deduplicates fixes so a resubmitted measurement does not generate a new event. Publication, authorized delivery, popup display, and guardian acknowledgment are four separate actions. S2 supplies publication and internal reads. S4 owns delivery and acknowledgment, and S3 owns popup display.

## Internal Python interfaces

| Entry point | Call and return value |
| --- | --- |
| `app.location.validator.validate_location` | `(payload, *, now, max_fix_age_seconds) -> LocationValidation`. Validates schema and age and exposes the normalized fix, recovered IDs, timestamp, and errors. |
| `services.locations.process_location` | `(payload, *, now=None) -> ProcessingResult`. Accepts a `LocationFix` or normalized mapping. Omit `now` for live ingestion. |
| `services.locations.get_geofence_status` | `(device_id, zone_id) -> GeofenceStatus \| None`. Reads the current snapshot. |
| `services.safe_zones.create_safe_zone` | `(SafeZoneCreate) -> SafeZoneRead`. |
| `services.safe_zones.get_safe_zone` | `(zone_id) -> SafeZoneRead`. |
| `services.safe_zones.get_safe_zones` | `(device_id, *, active_only=False) -> tuple[SafeZoneRead, ...]`. |
| `services.safe_zones.update_safe_zone` | `(zone_id, SafeZoneUpdate) -> SafeZoneRead`. |
| `services.safe_zones.delete_safe_zone` | `(zone_id) -> None`. |
| `app.geofence.distance.haversine_distance` | `(lat1, lon1, lat2, lon2) -> float` for validated coordinates. |
| `app.geofence.evaluator.evaluate_geofence` | `(LocationFix, SafeZoneRead, Settings) -> GeofenceEvaluation`. Also accepts the internal zone ORM model. This function evaluates geometry and accuracy. |
| `services.alerts.publish_alert` | `(AlertEvent) -> AlertEvent`. |
| `services.alerts.get_alerts` | `(*, device_id=None, event_type=None) -> tuple[AlertEvent, ...]`, in publication order. |

FastAPI routers can use `Depends(get_services)` and `Depends(get_db)` from `app.api.dependencies`. Register new routers in `app.api.router`. Use `app.services.create_services(sessions, settings)` for isolated tests or scripts.

### Persistence and errors

`python -m app.database.init_db` creates the `devices` and `safe_zones` tables when run from `backend/`. The FastAPI lifespan calls the same initializer. `python -m scripts.seed_data` creates missing demo rows. SQLite enforces foreign keys on each connection. The shared SQLAlchemy base is `app.database.base.Base`. Table creation is additive. Future schema changes need an explicit migration.

Device fields are `id`, `name`, `device_type` (`smartphone` or `wearable`), and `is_active`. New device IDs default to UUIDs. `D001` is the stable demo ID. S4 adds the `guardians`, `guardian_devices` (with an `owner` or `viewer` role), and `device_credentials` tables. `initialize_database` adds the `role` column to databases created before roles existed. Alert acknowledgments are kept in process memory, like alerts.

`SafeZoneCreate` and `SafeZoneUpdate` raise Pydantic `ValidationError` for invalid input. Creating a zone for an absent device raises `DeviceNotFoundError`. Get, update, and delete raise `SafeZoneNotFoundError` for absent zones. The zone list returns an empty sequence when no rows match. Service writes commit on success and roll back on error. Callers own transaction boundaries for writes made through the request session. Query or database failures propagate to the caller.

SQLite persists device and zone records. Restarting the process clears the in-memory observations, confirmation state, processed IDs, and alert events. Deduplication is scoped to retained process state, which grows with distinct fixes and events. Run one backend worker for a demo. Independent workers maintain independent state.

## Configuration

| Setting | Default | Purpose |
| --- | --- | --- |
| `APP_NAME` | `CLMS` | Swagger and application title. |
| `DATABASE_URL` | `sqlite:///./clms.db` | SQLite path relative to `backend/` when run from that directory. |
| `GEOFENCE_CONFIRMATION_FIXES` | `2` | Minimum consecutive qualifying fixes, configurable at two or more. |
| `MAX_FIX_GAP_SECONDS` | `30` | Greatest allowed gap between adjacent pending measurement timestamps. |
| `MAX_FIX_AGE_SECONDS` | `60` | Greatest allowed age of a measurement when used for confirmation. |
| `MAX_LOCATION_ACCURACY_METERS` | `50` | Greatest reported accuracy radius that qualifies for geofence confirmation. |

The age, gap, and accuracy values are prototype defaults for team and stakeholder review. The upper bounds are inclusive. The live clock currently rejects measurement timestamps later than processing time.

## Integration agreements to confirm

### S1

Provide a sample Arduino record and agree on the source of each normalized field, the original timestamp's format and timezone, a stable per-device fix ID, the coordinate units, and sampling cadence. Confirm whether Arduino reports accuracy, battery, or SOS and in which units. Supply null for unavailable optional measurements. Verify clock alignment and feed the normalized records through the authorized S4 entry point once it exists.

### S4

Authenticate the device or producer before passing a fix to S2 and bind the submitted device ID to the authenticated principal. Verify guardian–device access before reading status, retrieving alerts, or invoking Safe Zone services. An authenticated, attributable normalized mapping can be passed into `process_location` even when a measurement field is malformed, so S2 can clear an affected confirmation sequence. A device lookup in S2 is a business check.

| Implemented route | Authorization and result |
| --- | --- |
| `POST /api/v1/devices/{device_id}/locations` | `X-Device-Key` bound to the path device, or the shared `X-Device-Secret` fallback. The body `device_id` must match the path. Returns `ProcessingResult`: 200 for `ACCEPTED` or `DUPLICATE`, 422 for `INVALID`, `OUT_OF_ORDER`, `STALE`, or `FUTURE`, 404 for `UNKNOWN_DEVICE`, 403 for `INACTIVE_DEVICE`. |
| `GET` and `POST /api/v1/devices/{device_id}/safe-zones` | Any linked guardian can list. Only an `owner` can create. |
| `GET /api/v1/devices/{device_id}/safe-zones/{zone_id}` | Any linked guardian. A zone of another device returns 404. |
| `PATCH` and `DELETE /api/v1/devices/{device_id}/safe-zones/{zone_id}` | `owner` only. Zone ownership is checked first. |
| `GET /api/v1/devices/{device_id}/status` | Any linked guardian. Returns the device, the caller's role, each active zone's `GeofenceStatus` with name and geometry, the latest accepted fix, and server time. |
| `GET /api/v1/devices/{device_id}/alerts` | Any linked guardian. Each alert carries `acknowledged`, `acknowledged_at`, and `acknowledged_by`. |
| `POST /api/v1/devices/{device_id}/alerts/{event_id}/acknowledgment` | Any linked guardian. Idempotent. Returns 404 for an event of another device. |
| `POST /api/v1/auth/login`, `GET /api/v1/me`, `GET /api/v1/me/devices` | Login issues a Bearer JWT and locks an email after repeated failures (429). The others return the profile and the linked devices with roles. |

Errors use FastAPI's `{"detail": ...}` envelope. A missing or invalid Bearer token returns 401, an unlinked device or a viewer write returns 403, and request validation failures return 422. The [S4 report](module-reports/S4-report.md) documents the full design.

### S5

Update the per-device latest valid measurement time only when `refreshes_location` is true, using the maximum of the stored time and `fix_timestamp` if result callbacks can arrive concurrently. Compare that time with the S5 clock, including periods with no incoming fixes. Missing or poor accuracy can refresh the measurement timestamp while leaving geofence evidence unusable. Use `observation_quality` and each zone's classification for uncertainty, and treat `confirmed_state` as the latest historical confirmation. The getter exposes a snapshot. S5 should age the snapshot for display and warnings using its timer.

Confirm freshness and offline thresholds, whether offline is based on authenticated receipt or another signal, and how to handle SOS fields, battery values, and warning retries. S5 can validate with `validate_location`, access normalized optional fields on its returned `fix`, and publish its own events through the shared alert service.
