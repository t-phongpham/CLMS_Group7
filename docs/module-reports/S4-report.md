# S4 implementation report

Advanced Software Engineering · Children's Location Monitoring System

## 1. Module overview

S4 owns guardian authentication, authorization, and the REST API that connects S2's backend services to the frontend and to device ingestion. It builds on S2's shared `BackendServices` bundle without changing any existing S1/S2 contract: the geofence engine, Safe Zone CRUD, and alert publication are untouched.

## 2. Implemented features

- Guardian accounts (`guardians`, `guardian_devices` tables) and a device-access link that is the sole authorization mechanism — a guardian only sees devices they are linked to.
- Password hashing with PBKDF2-HMAC-SHA256 (stdlib `hashlib`, per-account random salt, constant-time comparison) — no third-party crypto dependency.
- `POST /api/v1/auth/login` issuing a signed JWT (`pyjwt`, HS256, configurable expiry).
- `GET /api/v1/me/devices`, `GET /api/v1/devices/{device_id}/status` (assembles device info with every active zone's live `GeofenceStatus`).
- The 4 Safe Zone CRUD routes from the backend contract, each authorizing the guardian against the path device, plus zone-ownership checks on read/patch/delete.
- `GET /api/v1/devices/{device_id}/alerts` and `POST .../alerts/{event_id}/acknowledgment`, with a new S4-owned, in-memory, idempotent `AcknowledgmentService`.
- `POST /api/v1/devices/{device_id}/locations` — device ingestion authenticated with a shared prototype secret (`X-Device-Secret` header), forwarding the normalized payload straight into S2's `process_location`.
- A small FastAPI exception-handler map turning S2's and S4's domain exceptions into 404/401/403 JSON responses (native `{"detail": ...}` envelope).
- A static-file mount serving the S3 frontend from the backend process (no second server for the demo).

## 3. Architecture and implementation

S4 follows S2's existing package shape: a `service.py` per concern, Pydantic schemas for the wire format, and routers registered through `app/api/router.py`. `app/auth/security.py` holds pure hashing/JWT functions; `app/auth/service.py`'s `GuardianService` does the three authorization queries (authenticate, authorize a device, list a guardian's devices). `BackendServices` (owned by S2, extended additively) now also carries `guardians` and `acknowledgments`, so every router reaches them the same way as `locations`/`safe_zones`/`alerts`: through `Depends(get_services)`.

Two FastAPI dependencies carry the authorization logic so routers stay thin: `get_current_guardian` decodes the Bearer JWT, and `require_device_access` (which also matches the path's `device_id` parameter) calls `GuardianService.authorize_device` and 403s on failure. Device ingestion uses a separate `require_device_secret` dependency — a single shared secret, not per-device credentials, which is an explicit scope cut documented in the backend contract as a future S1/S4 agreement.

No guardian self-registration exists. Guardians are seeded the same way the demo device and Safe Zone already are (`scripts/seed_data.py`), consistent with this being a prototype demo, not a production sign-up flow.

## 4. Requirements traceability

| Requirement | Status | Implementation and evidence |
| --- | --- | --- |
| API kết nối frontend và backend | Implemented | 8 routes cover login, device listing, status, Safe Zone CRUD, alerts, acknowledgment, and location ingestion; exercised end-to-end in `tests/test_api.py` and by manual `curl` walkthrough. |
| Authentication và Authorization | Implemented | JWT login + `get_current_guardian`; device-level authorization via `GuardianDevice` links, verified to both allow a linked device and 403 an unlinked one. |
| Quản lý quyền truy cập (access management) | Implemented for the prototype | A guardian's access is exactly its `GuardianDevice` rows; no broader role system since every linked guardian has full access in this scope. |
| Xác thực nguồn dữ liệu và bảo mật cơ bản | Partially implemented | Device ingestion requires a shared secret header; this is prototype-grade (one secret for all devices, not per-device credentials) and flagged as a follow-up once S1/S5 agree on device credential issuance. |

## 5. Testing and results

Run with `python -m pytest -q` from `backend/`. Result: **87 passed** (77 pre-existing S1/S2 tests, unaffected, plus 10 new S4 tests).

| Test case | Expected result | Actual result | Outcome |
| --- | --- | --- | --- |
| Password hashing | Round-trips the correct password and rejects a wrong one | Verified in `test_auth.py` | Pass |
| JWT round-trip | `decode_access_token` recovers the exact subject encoded by `create_access_token` | Verified | Pass |
| Guardian authentication | Seeded guardian logs in; wrong password and unknown email both raise `InvalidCredentialsError` | Verified | Pass |
| Device authorization | Linked device allowed, unlinked device raises `DeviceAccessDeniedError` | Verified | Pass |
| Guardian device listing | Returns only the guardian's linked devices | Verified | Pass |
| HTTP login | Correct credentials return a Bearer token; wrong credentials return 401 | Verified in `test_api.py` | Pass |
| Full HTTP walkthrough | Login → list devices → status → create/list/patch/delete a Safe Zone → ingest a location → list alerts all return the expected status codes and bodies | Verified | Pass |
| Authorization failures | Status for an unlinked device returns 403; a request with no Bearer token is rejected | Verified | Pass |
| Device ingestion secret | Wrong `X-Device-Secret` returns 401 | Verified | Pass |
| Baseline integration test update | `/health` and `/docs` still work; the OpenAPI schema and table set now include S4's additions instead of only S2's | Updated and passing in `test_integration.py` | Pass |

Manual verification (documented, not automated): a `curl` walkthrough against a running `uvicorn` process confirmed login, guardian-scoped device listing, device status assembly, Safe Zone create/patch/delete, the full missing-secret/wrong-secret/accepted device-ingestion path, a real `GEOFENCE_ENTER`/`GEOFENCE_EXIT` pair produced by two fix sequences through the real HTTP route (not the in-process replay script), alert listing, and idempotent acknowledgment (a repeat acknowledgment call returns the original timestamp unchanged) plus a 404 for acknowledging an unknown event.

## 6. Integration guide

- **S2** is unmodified except for one additive change: `BackendServices` gained `guardians` and `acknowledgments` fields, constructed the same way as its existing services.
- **S3** authenticates with `POST /api/v1/auth/login`, stores the returned Bearer token, and sends it on every subsequent request; a 401/403 response means the token is invalid/expired or the guardian lacks access to that device.
- **S1** should route real device ingestion through `POST /api/v1/devices/{device_id}/locations` with the `X-Device-Secret` header once S1 and S4 agree on whether to keep one shared secret or move to per-device credentials.
- **S5** reads alerts and acknowledgment status through the same `services.alerts`/`services.acknowledgments` objects S4 uses; no new contract is needed for S5 to also read `AcknowledgmentService.get(event_id)`.

The [backend contract](../backend-contract.md) defines the shapes these routes return; this report documents which of its "proposed routes" are now implemented.

## 7. Setup and running instructions

From `backend/`, after following the [backend README](../../backend/README.md) setup:

```sh
../.venv/bin/python -m pytest -q
../.venv/bin/python -m uvicorn app.main:app --reload
```

Demo guardian: `parent@demo.com` / `Demo1234!`, seeded by `scripts.seed_data` alongside `D001` and the School Safe Zone. Demo device-ingestion secret: `dev-ingest-secret` (override via `DEVICE_INGEST_SECRET` in `backend/.env`).

## 8. Limitations and future work

- Device ingestion uses one shared secret for all devices rather than per-device credentials — acceptable for a single-demo-device prototype, not for production.
- No guardian self-registration, password reset, or multi-guardian-per-device UI; guardians are seeded.
- Acknowledgment and guardian data share S2's process-local lifetime: a restart clears them, matching the rest of the prototype's in-memory state.
- Permission is binary (linked or not) with no role levels; add a role column to `GuardianDevice` only if a future requirement needs it.
