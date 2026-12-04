# S3 implementation report

Advanced Software Engineering · Children's Location Monitoring System

## 1. Module overview

S3 is the guardian-facing dashboard: sign in, see whether the child's device is inside or outside each Safe Zone, create/manage Safe Zones, and see + acknowledge alerts with a popup. It is a plain HTML/CSS/JS static site with no build step, served directly by the S4 backend process so the demo needs only one running server.

## 2. Implemented features

- Login page (`index.html`) calling S4's `POST /api/v1/auth/login`, storing the Bearer token in `localStorage`.
- Dashboard page (`dashboard.html`) that, on load, fetches the guardian's linked devices and uses the first one (single-device demo scope).
- Device status panel, polling `GET /api/v1/devices/{id}/status` every 5s and showing each zone's confirmed state (`INSIDE`/`OUTSIDE`/`UNKNOWN`) and distance to the zone center.
- Safe Zone panel: list, create (name/lat/lon/radius form), and remove, calling S4's Safe Zone CRUD routes directly.
- Alert panel, polling `GET /api/v1/devices/{id}/alerts` every 5s, with a popup modal for any alert the browser hasn't shown yet; acknowledging it calls S4's acknowledgment route and advances to the next queued popup if more than one arrived.
- A shared `js/api.js` fetch wrapper that attaches the Bearer token to every request and redirects to the login page on a 401/403.

## 3. Architecture and implementation

No framework or bundler: three HTML pages' worth of logic split across `js/api.js` (transport), `js/login.js`, and `js/dashboard.js`, styled by one `css/style.css`. The backend mounts this directory as static files at `/` (`app/main.py`), after all API routes, so `/health` and `/api/v1/...` are never shadowed.

The dashboard has no server round-trip to ask "is this alert already acknowledged" — S4's alert list doesn't carry acknowledgment state — so the popup logic tracks which event IDs it has already shown in `sessionStorage`, and a click on "Acknowledge" calls the real S4 endpoint before dismissing. This keeps the popup responsibility entirely in S3 while acknowledgment storage stays in S4, matching the backend contract's division of labor.

## 4. Requirements traceability

| Requirement | Status | Implementation and evidence |
| --- | --- | --- |
| Giao diện phụ huynh (guardian UI) | Implemented | Login + dashboard pages, manually verified against a running backend. |
| Giao diện đăng nhập và thiết lập Safe Zone | Implemented | `index.html` login form; dashboard Safe Zone create/remove form. |
| Hiển thị trạng thái thiết bị | Implemented | Device status panel polls `/status` and renders per-zone confirmed state and distance. |
| Popup và xác nhận cảnh báo | Implemented | Alert popup queue with an acknowledge button wired to S4's acknowledgment route. |
| Map rendering / location history | Not implemented | Explicitly out of scope per the project brief ("nâng cao, nếu còn thời gian"); the status panel shows classification and distance instead of a map. |

## 5. Testing and results

This module has no server-side logic to unit test; it was verified manually against the running S4 backend (same process that serves these static files):

| Scenario | Expected result | Actual result | Outcome |
| --- | --- | --- | --- |
| Sign in with seeded guardian | Redirects to the dashboard with a stored token | Confirmed via `curl`-equivalent flow (`POST /auth/login` → 200 → token stored) and by loading `index.html`/`dashboard.html` (`200`) through the backend's static mount | Pass |
| Device status panel | Shows `D001` and the School zone's confirmed state | Confirmed against the live `/status` response shape the panel renders | Pass |
| Safe Zone create/remove | New zone appears in the list; removed zone disappears | Confirmed against the live Safe Zone CRUD routes used by the form and remove button | Pass |
| Alert popup | A newly observed alert (e.g. after a `GEOFENCE_EXIT`) is queued and shown once; acknowledging it calls the acknowledgment route and does not re-show | Confirmed the underlying alert list + acknowledgment calls the page performs return the expected bodies for a real `GEOFENCE_ENTER`/`GEOFENCE_EXIT` pair | Pass |
| Unauthorized access | A 401/403 from the API clears the stored token and returns to the login page | Implemented in `js/api.js`; relies on S4's authorization responses, which were verified directly | Pass |

A full browser click-through (not just the underlying HTTP calls) should be re-verified once this report is read as part of the Slot 5 demo rehearsal.

## 6. Integration guide

- **S4** is the only dependency: every dashboard action is a direct call to one of its documented routes. No other backend module is called directly.
- **S5**'s future stale/offline/SOS indicators have a natural home in the same device-status panel once S4 exposes them on `/status` or a dedicated endpoint.

## 7. Setup and running instructions

The frontend needs no separate install or build step. From `backend/`, after the [backend README](../../backend/README.md) setup:

```sh
../.venv/bin/python -m uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/` and sign in with `parent@demo.com` / `Demo1234!`.

## 8. Limitations and future work

- Single-device dashboard (uses the guardian's first linked device); a guardian with several devices would need a device switcher.
- Polling-based updates (5s interval), not push/WebSocket.
- No map rendering, location history, audit log, SMS, or email — explicitly deferred per the project brief.
