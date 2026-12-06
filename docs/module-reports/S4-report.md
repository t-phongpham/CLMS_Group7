# S4 implementation report

Advanced Software Engineering · Children's Location Monitoring System

## 1. Module overview

S4 owns the REST API between the guardian dashboard, the device data sources, and the S2 backend services. It authenticates guardians and devices, authorizes every device-scoped request, enforces access levels, and delivers alerts and acknowledgments. S4 uses S2's shared `BackendServices` bundle and leaves the geofence engine, Safe Zone service, and alert publication unchanged.

## 2. Implemented features

| Method and path | Credential | Access | Result |
| --- | --- | --- | --- |
| `POST /api/v1/auth/login` | Email and password | Public | Bearer JWT with `expires_in`. Returns 401 for bad credentials and 429 with `Retry-After` after repeated failures. |
| `GET /api/v1/me` | Bearer | Any guardian | Guardian profile: `id`, `email`, `name`. |
| `GET /api/v1/me/devices` | Bearer | Any guardian | Linked devices with the guardian's `role` on each. |
| `GET /api/v1/devices/{device_id}/status` | Bearer | Owner or viewer | Device, caller role, every active zone's live `GeofenceStatus` plus zone name and geometry, the latest accepted fix, and `server_time`. |
| `GET /api/v1/devices/{device_id}/safe-zones` | Bearer | Owner or viewer | All zones of the device, including paused zones. |
| `GET /api/v1/devices/{device_id}/safe-zones/{zone_id}` | Bearer | Owner or viewer | One zone. Returns 404 when the zone belongs to another device. |
| `POST /api/v1/devices/{device_id}/safe-zones` | Bearer | Owner | 201 with the created zone. |
| `PATCH /api/v1/devices/{device_id}/safe-zones/{zone_id}` | Bearer | Owner | Updated zone. S2 resets that zone's confirmation state. |
| `DELETE /api/v1/devices/{device_id}/safe-zones/{zone_id}` | Bearer | Owner | 204. |
| `GET /api/v1/devices/{device_id}/alerts` | Bearer | Owner or viewer | Alerts in publication order with `acknowledged`, `acknowledged_at`, and `acknowledged_by`. `?unacknowledged_only=true` filters open alerts. |
| `POST /api/v1/devices/{device_id}/alerts/{event_id}/acknowledgment` | Bearer | Owner or viewer | Idempotent acknowledgment. A repeat returns the first record. |
| `POST /api/v1/devices/{device_id}/locations` | `X-Device-Key`, or the shared `X-Device-Secret` | The device itself | S2 `ProcessingResult`, with the HTTP status mapped from `status`. |

Location ingestion status mapping:

| `ProcessingResult.status` | HTTP |
| --- | --- |
| `ACCEPTED`, `DUPLICATE` | 200 |
| `INVALID`, `OUT_OF_ORDER`, `STALE`, `FUTURE` | 422 |
| `UNKNOWN_DEVICE` | 404 |
| `INACTIVE_DEVICE` | 403 |

The body is always the full `ProcessingResult`, so S1 and S5 can read `status`, `rejection_reason`, `validation_errors`, zone snapshots, and generated events for every outcome. A missing or wrong device credential returns 401. A body `device_id` that differs from the path returns 422.

## 3. Architecture and implementation

S4 follows S2's package layout: one service per concern, Pydantic schemas for the wire format, and routers registered in `app/api/router.py`. All services hang off `BackendServices` and reach routers through `Depends(get_services)`.

| Concern | Implementation |
| --- | --- |
| Guardian passwords | PBKDF2-HMAC-SHA256, 390,000 iterations, per-account random salt, constant-time comparison (`app/auth/security.py`). Email lookup is case-insensitive. |
| Guardian sessions | HS256 JWT with `sub`, `iat`, and `exp`. `JWT_SECRET_KEY` must be at least 32 characters, or startup fails. |
| Device authentication | Per-device keys in the `device_credentials` table, stored as SHA-256 hashes and compared in constant time (`app/auth/device_keys.py`). A key is bound to its device, so a valid key for D002 is rejected on D001's path. `python -m scripts.issue_device_key <device_id>` rotates a key and revokes the old one. The shared `DEVICE_INGEST_SECRET` remains as a prototype fallback. An empty value disables it. |
| Access levels | `guardian_devices.role` is `owner` or `viewer`. `get_device_role` authorizes the link once per request. `require_device_access` admits both roles. `require_device_owner` guards Safe Zone writes. Both roles can acknowledge alerts. |
| Brute-force protection | `LoginThrottle` locks an email after `LOGIN_MAX_ATTEMPTS` failures within `LOGIN_LOCKOUT_SECONDS`, returns 429 with `Retry-After`, and resets on success. |
| Latest fix | `TelemetryService` keeps the newest accepted fix per device together with its receipt time. The ingestion route records a fix only when `refreshes_location` is true, so rejected or duplicate input never moves the marker. |
| Acknowledgment | `AcknowledgmentService` stores the first acknowledgment per event. `AlertRead` joins it onto each alert for the dashboard. |
| HTTP hardening | Every response carries `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, and `Permissions-Policy`. API responses use `Cache-Control: no-store`, and static files use `no-cache` so a redeployed dashboard is never served stale. A missing token returns 401 with `WWW-Authenticate: Bearer`. |
| Schema migration | `initialize_database` creates `device_credentials` and adds `guardian_devices.role` with default `owner` to databases created by the earlier S4 version. Old `clms.db` files keep working. |
| Frontend safety | The dashboard escapes every server value before inserting HTML. A Safe Zone named `<script>` renders as text. |

Fixes to the earlier S4 version:

- Domain exception handlers passed `status_code` as the response body (`JSONResponse(status_code, {...})`) and would have crashed on use. They now build `JSONResponse(status_code=..., content=...)`.
- The previous frontend signed the user out on any 403. A viewer who tried an owner action lost the session. Only 401 now clears the token.
- The previous dashboard inserted zone names with `innerHTML`, which was a stored XSS hole.
- S1 scripts sent no device credential, so every real or simulated fix was rejected with 401. S1 now sends `X-Device-Key`.

## 4. Requirements traceability

| Requirement | Status | Evidence |
| --- | --- | --- |
| API kết nối frontend và backend | Implemented | 12 routes above. The dashboard uses only these routes. `tests/test_api.py`, `tests/test_security.py`. |
| Authentication và Authorization | Implemented | JWT login, Bearer dependency, per-request guardian–device authorization. Tests cover 401 without or with a bad token and 403 for an unlinked device. |
| Quản lý quyền truy cập | Implemented | Owner and viewer roles. Viewers read status, zones, and alerts and acknowledge alerts. Zone create, patch, and delete return 403. |
| Xác thực nguồn dữ liệu | Implemented | Hashed per-device keys bound to the path device, with key rotation. Ingestion also checks the body `device_id` against the path. |
| Bảo mật cơ bản | Implemented for the prototype | Login throttling, salted password hashing, minimum JWT secret length, security headers, no-store API caching, and output escaping in the dashboard. |

## 5. Testing and results

Run from `backend/` with `../.venv/bin/python -m pytest -q`. Result: **104 passed** on macOS with Python 3.12. That is 77 S2 tests, 10 earlier S4 tests, 13 new security tests in `tests/test_security.py`, and 4 end-to-end S1 tests in `tests/test_slot1_ingestion.py`.

| Test | Expected | Outcome |
| --- | --- | --- |
| Device key binding | The D001 key works on D001. A wrong key and D002's key on D001 return 401. D002's key works on D002. | Pass |
| Key rotation | After `issue`, the old key returns 401 and the new key returns 200. | Pass |
| Shared secret fallback | The configured secret is accepted, no header returns 401, and an empty secret disables the fallback. | Pass |
| Ingestion status codes | Duplicate returns 200, latitude 999 returns 422 `INVALID` with the field error, a future timestamp returns 422 `FUTURE`, an older timestamp returns 422 `OUT_OF_ORDER`, and a path/body mismatch returns 422. | Pass |
| Viewer role | A viewer lists devices with role `viewer`, reads status and zones, and acknowledges alerts. POST, PATCH, and DELETE on zones return 403. | Pass |
| Alert acknowledgment state | A new alert reports `acknowledged=false`. A repeat acknowledgment returns the same record. The open filter then returns nothing. An unknown event returns 404. | Pass |
| Status enrichment | Zone name and radius appear before any fix. After an accepted and an invalid fix, `last_fix` shows the accepted one. | Pass |
| Profile and tokens | `/me` excludes the password hash. No token returns 401 with `WWW-Authenticate`. A malformed token returns 401. | Pass |
| Login throttling | Login is case-insensitive. Three failures lock that email with 429 and `Retry-After`. Another account is unaffected. The lock expires after the configured window. | Pass |
| Telemetry ordering | An older fix never replaces a newer one. | Pass |
| Security headers | `nosniff`, `DENY`, and `no-store` are present. The dashboard is served at `/`. | Pass |
| Legacy database migration | A `guardian_devices` table without `role` gains the column with value `owner`. Re-running is a no-op. | Pass |
| S1 normal route over HTTP | `slot1/data/test_normal_route.csv` with the device key produces `GEOFENCE_EXIT` at NR-007 and `GEOFENCE_ENTER` at NR-016 for HCMUT Campus and ends `INSIDE`. | Pass |
| S1 border jitter | No campus alert. Overlapping accuracy keeps every fix `UNCERTAIN`. | Pass |
| S1 stationary | Silent initial confirmation to `INSIDE` and no alerts. | Pass |
| S1 invalid and stale | IS-001 and IS-012 return 200. Rows 3–11 return 422 with `INVALID` or `OUT_OF_ORDER`. | Pass |

Manual verification against a running server on localhost:

- `slot1/src/simulator.py` with `--device-key` sent all 20 normal-route rows. The terminal printed `backend=ACCEPTED`, with `events=GEOFENCE_EXIT(HCMUT Campus)` at NR-007 and `events=GEOFENCE_ENTER(HCMUT Campus)` at NR-016.
- In Chrome, the dashboard showed the exit popup, the marker moving out and back, both zone circles turning red and then green again, and the safety tile switching to "Outside all zones" and back. Acknowledging moved each alert from Open to acknowledged.
- The viewer account saw the same live data with no editing controls.

## 6. Integration guide

- **S1** sends each fix to `POST /api/v1/devices/{device_id}/locations` with `X-Device-Key`. `slot1/.env.example` contains the demo key. The simulator and Arduino reader print the backend's `status` and events for every row.
- **S2** is unchanged apart from the additive `BackendServices` fields `device_keys`, `telemetry`, and `login_throttle`.
- **S3** signs in, keeps the token in `localStorage`, and calls only the routes above. The `role` field decides whether editing controls appear.
- **S5** can read `services.telemetry.get(device_id)` for the last accepted measurement time, receipt time, battery, and SOS flag. It can publish `DEVICE_OFFLINE`, `STALE_LOCATION`, `LOW_BATTERY`, or `SOS` events through `services.alerts.publish_alert`. Those events appear in the dashboard list and popup with acknowledgment, without frontend changes.

## 7. Setup and running

```sh
python3 -m venv .venv
cd backend
../.venv/bin/python -m pip install -r requirements.txt
../.venv/bin/python -m scripts.seed_data
../.venv/bin/python -m uvicorn app.main:app --reload
```

| Demo account | Password | Role |
| --- | --- | --- |
| `parent@demo.com` | `Demo1234!` | Owner of D001 |
| `viewer@demo.com` | `Viewer1234!` | Viewer of D001 |

D001's demo device key is `clms-demo-d001-device-key`. Rotate it with `../.venv/bin/python -m scripts.issue_device_key D001`. The seed creates the School zone, 100 m around 10.7700, 106.6600, and the HCMUT Campus zone, 200 m around 10.7730, 106.6590, which matches the S1 datasets.

## 8. Limitations

- Alerts, acknowledgments, geofence state, the latest fix, and login throttle counters live in process memory. A restart clears them, consistent with S2. Run one worker.
- Tokens cannot be revoked before they expire. There is no refresh token, password reset, or self-registration. Guardians and device links are seeded.
- The shared ingestion secret remains enabled by default for backward compatibility. Set `DEVICE_INGEST_SECRET=` to require per-device keys only.
- Demo credentials and the demo device key are in the repository. Change them and `JWT_SECRET_KEY` before any non-demo deployment, and serve over HTTPS.
