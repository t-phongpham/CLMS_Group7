# Handover to S5: integration, demo, and next steps

This guide lets the S5 owner run the integrated system and record the demo without help from S1–S4. Data flows from the S1 simulator or Arduino reader through authenticated S4 ingestion into the S2 geofence engine, and then to the S3 dashboard.

```mermaid
flowchart LR
    Sim["S1 simulator or Arduino reader"] -->|"POST /locations + X-Device-Key"| API["S4 API"]
    API --> Engine["S2 geofence engine"]
    Engine --> Alerts["Alert service"]
    API --> Telemetry["Latest fix"]
    Dashboard["S3 dashboard"] -->|"Bearer JWT, every 3 s"| API
    Alerts --> API
    Telemetry --> API
```

## 1. What is ready

| Module | State |
| --- | --- |
| S1 | Simulator and Arduino reader send `X-Device-Key` and print the backend verdict and generated events for every row. `--fresh-ids` replays a dataset without restarting the backend. |
| S2 | Unchanged geofence engine with two-fix confirmation and accuracy-aware classification. |
| S3 | Dashboard with live map, zone status, Safe Zone management, alert popups, and owner and viewer views. |
| S4 | JWT login with lockout, owner and viewer roles, per-device keys, alert acknowledgment state, latest-fix telemetry, and mapped HTTP status codes. |
| Tests | 104 automated tests, including the four S1 datasets replayed over HTTP. |

## 2. One-time setup

Use Python 3.11 or newer. From the repository root on macOS or Linux:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt -r slot1/requirements.txt
cp slot1/.env.example slot1/.env
cd backend
../.venv/bin/python -m scripts.seed_data
```

On Windows PowerShell, replace `.venv/bin/python` with `.venv\Scripts\python.exe` and `cp` with `copy`.

The seed command prints the demo accounts and device key. It is safe to run again.

## 3. Run the system

Terminal 1 starts the backend and dashboard:

```sh
cd backend
../.venv/bin/python -m uvicorn app.main:app
```

Open <http://127.0.0.1:8000/> and click the **Owner** demo account. Swagger UI is at <http://127.0.0.1:8000/docs>.

Terminal 2 sends GPS data:

```sh
cd slot1
../.venv/bin/python src/simulator.py --file data/test_normal_route.csv --interval 1.5
```

The simulator reads `DEVICE_KEY` and `TARGET_ENDPOINT` from `slot1/.env`. Each line ends with `backend=<status>` and lists any events.

Do not run `slot1/src/mock_receiver.py` at the same time, because it also uses port 8000.

## 4. Demo script (about 8 minutes)

The [S3 screenshots](module-reports/S3-report.md#screenshots) show what each screen should look like.

| # | Action | What to show |
| --- | --- | --- |
| 1 | Open the sign-in page and click Owner. | Branded sign-in page. The dashboard shows School and HCMUT Campus zones on the map, both UNKNOWN until fixes arrive. |
| 2 | Run `test_normal_route.csv --interval 1.5`. | NR-001 and NR-002 confirm INSIDE HCMUT Campus silently. The marker walks east. At NR-006 the zone card shows "Confirming outside (1 fix)". |
| 3 | Wait for NR-007. | The terminal prints `events=GEOFENCE_EXIT(HCMUT Campus)`. The dashboard shows the warning popup, the campus circle turns red, and the safety tile reads "Outside all zones". Click Acknowledge. |
| 4 | Wait for NR-016. | One `GEOFENCE_ENTER` alert, an info popup, and the circle turns green again. There is exactly one exit and one entry alert. |
| 5 | Run `test_border_jitter.csv --interval 1 --fresh-ids`. | The device hovers 195–206 m from the center. The 5 m accuracy circle overlaps the boundary, so every fix is UNCERTAIN and no alert fires. This shows anti-spam behavior. |
| 6 | Run `test_invalid_stale.csv --interval 1 --raw --fresh-ids`. | The terminal shows `FAIL 422` with `backend=INVALID` for out-of-range, missing, or non-numeric coordinates and `backend=OUT_OF_ORDER` for old timestamps, each with the reason. Rejected rows never move the marker. IS-002 at (0, 0) is schema-valid today and is accepted, so the marker jumps to (0, 0) until IS-012 arrives. Rejecting it is an S5 task, listed in section 6. |
| 7 | Click "Pick center on map", click near the device, name it "Home", and add it. | The new gray circle starts UNKNOWN and confirms after the next fixes. Toggle its switch to pause it and show the dashed outline, then remove it. |
| 8 | Sign out and click Viewer. | Same live data, no editing controls, and a view-only note. In Swagger, `POST /safe-zones` with a viewer token returns 403. |
| 9 | Run the security checks in section 5. | 401 for a wrong device key and 429 after repeated wrong passwords. |
| 10 | Run `../.venv/bin/python -m pytest -q` in `backend/`. | `104 passed`. |

To replay the normal route again, add `--fresh-ids` or restart the backend. Without either, every row returns `DUPLICATE` because the backend remembers fix IDs for the life of the process.

## 5. Security checks for the demo

Run these with the backend running:

```sh
curl -s -o /dev/null -w "%{http_code}\n" -X POST http://127.0.0.1:8000/api/v1/devices/D001/locations \
  -H "Content-Type: application/json" -H "X-Device-Key: wrong-key" \
  -d '{"fix_id":"X1","device_id":"D001","latitude":10.773,"longitude":106.659,"timestamp":"2026-12-06T10:00:00+07:00"}'

for i in 1 2 3 4 5 6; do
  curl -s -o /dev/null -w "%{http_code} " -X POST http://127.0.0.1:8000/api/v1/auth/login \
    -H "Content-Type: application/json" -d '{"email":"viewer@demo.com","password":"wrong"}'
done; echo
```

Expected output: `401`, then `401 401 401 401 401 429`. The lockout lasts `LOGIN_LOCKOUT_SECONDS`, 300 by default, or until the backend restarts.

## 6. Where S5 plugs in

| S5 task | Hook |
| --- | --- |
| Stale and offline detection | `services.telemetry.get(device_id)` returns the latest accepted `fix` with `timestamp` (measurement time) and `received_at` (receipt time). Run a background task that compares them with the clock and publishes `STALE_LOCATION` or `DEVICE_OFFLINE`. |
| Invalid data | Every rejected fix returns 422 with `status`, `rejection_reason`, and `validation_errors`. S2 already clears pending confirmation on invalid input. S2 still accepts the GPS "no fix" coordinate (0, 0), which S1 drops in standard mode but sends with `--raw`. Reject it in `app/location/validator.py` or before `process_location` in the ingestion route, then add a test next to `tests/test_slot1_ingestion.py`. |
| SOS | `last_fix.sos` reaches the dashboard, which shows "SOS reported" and a red marker. Publish an `SOS` alert with severity `CRITICAL` from the ingestion path or a monitor to get the popup. |
| Low battery | `last_fix.battery` is on `/status`. Publish `LOW_BATTERY` below the agreed threshold. |
| Alerts in the UI | Any `AlertEvent` published with `services.alerts.publish_alert(...)` appears in the list and popup and can be acknowledged. The frontend needs no change. |

Use a stable `event_id` per condition, for example `f"stale-{device_id}-{fix_id}"`, so a repeating monitor does not create duplicate alerts. The alert service deduplicates by ID.

## 7. Troubleshooting

| Symptom | Fix |
| --- | --- |
| Simulator prints `backend=DUPLICATE` | Add `--fresh-ids`, or restart the backend. |
| Simulator prints `FAIL 401` | Check `DEVICE_KEY` in `slot1/.env`. It must be `clms-demo-d001-device-key` unless the key was rotated. |
| Simulator cannot connect | Start the backend first and check that nothing else uses port 8000. |
| Dashboard shows UNKNOWN for a long time | Each zone needs two consecutive usable fixes within 30 s. Use `--interval 1.5` or less. |
| Alerts disappeared | The backend was restarted. Alerts and geofence state are in memory by design. |
| Map area shows a notice instead of a map | The computer is offline, so Leaflet or the tiles cannot load. Status, zones, and alerts still work. |
| Every fix is `OUT_OF_ORDER` or `STALE` | The computer clock is wrong. Fixes older than 60 s or with earlier timestamps are rejected. |
| Signed out with "session has ended" | The JWT expired after 24 h or `JWT_SECRET_KEY` changed. Sign in again. |

## 8. Reference

- [S4 report](module-reports/S4-report.md): routes, status codes, security design, tests.
- [S3 report](module-reports/S3-report.md): dashboard features and verification.
- [S2 report](module-reports/S2-report.md) and [backend contract](backend-contract.md): geofence rules and data contracts.
- [S1 handover](../slot1/HANDOVER_REPORT.md): datasets and Arduino Cloud setup.
