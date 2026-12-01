# S2 implementation report

Advanced Software Engineering · Children's Location Monitoring System

## 1. Module overview

S2 provides the shared backend and geofence engine for the CLMS prototype. It accepts normalized GPS observations, evaluates circular Safe Zones, and generates events when a device's confirmed geofence state changes. S1 supplies location data, S4 owns authenticated API access, and S5 consumes validation and observation status for safety features.

## 2. Implemented features

- FastAPI startup, health check, Swagger UI, and a router registration point.
- SQLite storage for devices and Safe Zones, with foreign keys, transactions, and repeatable demo seeding.
- A normalized location contract with validation, UTC conversion, and temporal rejection.
- Circular Safe Zone create, read, list, update, and delete services, with multiple zones per device.
- Accuracy-aware geofence classification, consecutive-fix confirmation, and independent per-zone state.
- Session-local alert generation, retrieval, and deduplication.
- Fast and real-time CSV replay, deterministic tests, and an integration contract.

## 3. Architecture and implementation

The backend is a modular monolith. FastAPI initializes SQLite and creates a shared service bundle at startup. SQLAlchemy persists devices and Safe Zones. It commits zone changes in a transaction, then clears affected geofence state while holding the same lock used by location processing.

The location service checks schema constraints, device eligibility, fix IDs, and measurement time. It discards duplicates and late arrivals before they can interrupt pending confirmation. The service exposes both the latest observation and the last confirmed state. These can differ, such as when an accepted location has missing accuracy or overlaps the zone boundary.

The Haversine formula uses an Earth radius of 6,371,000 m. For sufficiently accurate fixes, the evaluator checks whether the reported accuracy circle lies within the Safe Zone, lies strictly outside it, or overlaps its boundary. The reported radius represents an estimate of measurement error.

Each device and zone pair starts in `UNKNOWN`. By default, two consecutive qualifying fixes within the configured timing limits establish the initial state or confirm a transition. Initial confirmation is silent. A confirmed exit or entry creates an alert with a UUID and the confirming measurement timestamp. Additional fixes in the same confirmed state produce no event. Device-scoped fix IDs protect against repeated submissions. The shared sink also recognizes repeated publication by event ID.

## 4. Requirements traceability

The project brief supplies the requirement identifiers used below. Status reflects the S2 prototype.

| Requirement | Status | Implementation and evidence |
| --- | --- | --- |
| FR-03 · Periodic location fix processing | Partially implemented | S2 processes normalized observations and the replay simulates periodic input. Real Arduino ingestion and durable GPS storage remain pending. |
| FR-06 · Safe Zones and confirmed transitions | Implemented for the S2 prototype | Circular zones, accuracy-aware classification, initial confirmation, and two-fix entry and exit are exercised by service and replay tests. Guardian management routes belong to S4. |
| RE-02 · Exactly one alert for eligible transitions within the specified time limit | Partially implemented | The single-process tests establish one generated event per tested eligible transition, including concurrent duplicate submissions. System timing, delivery, persistence across restarts, and production performance against the 99% target remain unverified. |
| HZ-02 · Incorrect or misleading location information | Partially mitigated | Validation, uncertainty classification, and separate confirmed and observation fields reduce the chance of presenting an unreliable fix as a fresh confirmation. Warning and display behavior require S5 and S3 integration. |
| SR01 · Stale Location Detection and Warning | Partially implemented | S2 rejects over-age fixes and exposes eligibility and measurement timestamps. Continuous staleness checks and warning generation belong to S5. |

## 5. Testing and results

The suite ran on Windows with Python 3.12 using `python -m pytest -q`. Result **77 passed**. Tests use isolated SQLite databases and controlled measurement clocks.

| Test case | Expected result | Actual result | Outcome |
| --- | --- | --- | --- |
| Haversine calculation | Match zero, known distances, dateline, and edge cases | All asserted distances and numerical stability checks matched | Pass |
| Location validation | Normalize timezone, preserve missing optional data, and reject malformed or ineligible fixes | UTC conversion, field constraints, and freshness boundaries matched | Pass |
| Safe Zone CRUD | Persist valid zones, reject invalid references, and clear stale state after edits | CRUD, rollback, foreign keys, and state reset matched | Pass |
| Geofence evaluation | Classify clear inside and outside fixes and handle boundary or accuracy uncertainty | Classifications matched, including equality at each boundary | Pass |
| Transition behavior | Require consecutive, fresh evidence and isolate devices and zones | Initial confirmation, entry, exit, interruption, timing, and isolation matched | Pass |
| Duplicate and late arrivals | Leave pending evidence intact and emit one event for simultaneous retries | Concurrent retries produced three duplicate results and one event. Late data left the snapshot intact. | Pass |
| CSV replay and retransmission | F004 emits one exit, F007 emits one entry, and replayed fix IDs create no new events in the same session | Both fast and real-time runs printed exactly two events. In the test, all seven resent fixes were duplicates. | Pass |
| SQLite seed and localhost HTTP | Seeding twice yields one demo device and one zone. Health, docs, and OpenAPI return HTTP 200. | All three endpoints returned 200 from Uvicorn. The repeated seed preserved a single demo pair. | Pass |

## 6. Integration guide

- **S1** maps Arduino source fields to `LocationFix`, preserves the original measurement time and timezone, assigns a stable fix ID per device, and supplies null for unavailable optional fields.
- **S4** registers authenticated routes in the shared API router and uses `get_services` and `get_db` dependencies. Authorize access and bind the request to the registered device before invoking location, Safe Zone, status, or alert services.
- **S5** reads `ProcessingResult.refreshes_location` and `fix_timestamp` to track the last valid measurement. It uses observation quality and zone classification for uncertainty and publishes safety alerts through the shared alert service.

The [backend contract](../backend-contract.md) defines the result shapes, service signatures, route proposals, and integration assumptions.

## 7. Setup and running instructions

Run from the repository root with Python 3.11 or newer.

```sh
python -m venv .venv
cd backend
../.venv/bin/python -m pip install -r requirements.txt
../.venv/bin/python -m app.database.init_db
../.venv/bin/python -m scripts.seed_data
../.venv/bin/python -m uvicorn app.main:app --reload
```

Run replay and tests in a separate terminal from `backend/`.

```sh
../.venv/bin/python -m scripts.replay_mock_data
../.venv/bin/python -m scripts.replay_mock_data --real-time
../.venv/bin/python -m pytest -q
```

[PowerShell commands](../../backend/README.md) use the Windows virtual environment interpreter.

## 8. Slot 5 demo

1. Initialize SQLite, seed the `D001` device and the 100 m School Safe Zone, and start the backend. Show `/health` and `/docs` on localhost.
2. Run `python -m scripts.replay_mock_data --real-time` with the virtual environment interpreter. The standalone replay creates an isolated copy of the same seed data.
3. At F001, show pending `INSIDE`. At F002, show confirmed `INSIDE` and the absence of an event.
4. At F003, show one pending `OUTSIDE` observation while the confirmed state remains `INSIDE`. At F004, show the single `GEOFENCE_EXIT` event.
5. At F005, show that the device remains `OUTSIDE` without a second exit alert.
6. At F006, show one pending `INSIDE` observation. At F007, show confirmed `INSIDE`, one `GEOFENCE_ENTER` event, and the total of two events.
7. To demonstrate resubmission, run `python -m pytest -q -k complete_csv`. This test replays all seven fixes in one process and verifies that the event count remains two.

## 9. Limitations and future work

- Validation and demos use simulated fixes while real Arduino data is pending. The supplied accuracy, battery, and SOS values are simulated.
- SQLite persistence covers device and Safe Zone records. Durable GPS history, map rendering, and database redundancy remain future work.
- Process restart or reload clears geofence state, processed IDs, and alert events. Live state grows with distinct fixes and events. The demo uses one worker because workers have independent state.
- Device authentication, guardian authorization, secured APIs, and acknowledgment belong to S4. Continuous safety warnings and SOS handling belong to S5. Guardian popups belong to S3.
- S1, S4, and S5 should agree on sampling cadence, clock synchronization, input age, and usable accuracy before applying the prototype thresholds to live data.
