# S3 implementation report

Advanced Software Engineering · Children's Location Monitoring System

## 1. Module overview

S3 is the guardian dashboard. A guardian signs in, sees where the child's device is relative to each Safe Zone, manages Safe Zones on a map, and receives and acknowledges alerts. It is a static HTML, CSS, and JavaScript site with no build step. The backend serves it at `/`, so the demo needs one server.

## 2. Implemented features

| Area | Behavior |
| --- | --- |
| Sign in (`index.html`) | Email and password form with inline errors, a lockout message on 429, a session-expired notice, and one-click Owner and Viewer demo accounts. A signed-in visitor is sent straight to the dashboard. |
| Summary tiles | Safety status (in a Safe Zone, outside all zones, waiting for confirmation, SOS, or inactive device), time since the last fix with a stale warning after 60 s, battery level, and the count of open alerts. |
| Live map | Leaflet map with every Safe Zone drawn as a circle colored by its confirmed state: green inside, red outside, gray unknown, dashed when paused. The latest position appears with its accuracy circle. The marker turns gray when stale and red on SOS. Recenter fits all zones and the device. |
| Zone status | Each active zone shows its confirmed state, distance from the center, radius, any pending confirmation such as "Confirming outside (1 fix)", and a note when GPS quality blocks confirmation. |
| Safe Zone management | Owners create zones by typing coordinates or clicking "Pick center on map" with a live radius preview. They can edit, pause or resume with a switch, and remove with a two-step confirmation. Clicking a zone zooms the map to it. Viewers see the list and a view-only note. |
| Alerts | Open and All filters. Each alert shows type, zone, severity, measurement time, relative age, and who acknowledged it. Unacknowledged alerts open a popup queue with Acknowledge and Later. Later hides an alert from popups for the browser session but keeps it open in the list. The tab title shows the open count. |
| Device card | Device ID, the guardian's access level, coordinates, accuracy, measured and received times, fix ID, and a Reporting, Stale, or No signal badge. |
| Connection indicator | "Live" with the last refresh time, or "Offline" with a toast when the server stops responding and another when it recovers. |
| Multiple devices | A device picker appears when a guardian is linked to more than one device. The choice is remembered. |

### Screenshots

These are captured from the running system after replaying `slot1/data/test_normal_route.csv`.

Owner dashboard after the device left HCMUT Campus and returned. Both alerts are acknowledged, the campus circle is green, and School is red.

![Owner dashboard](../images/dashboard-owner.jpg)

Warning popup when the exit is confirmed at NR-007.

![Alert popup](../images/alert-popup.jpg)

Adding a Safe Zone with "Pick center on map". The dashed circle previews the new zone before it is saved.

![Safe Zone editor](../images/safe-zone-editor.jpg)

Viewer account with the same live data, no editing controls, and a view-only note.

![Viewer dashboard](../images/dashboard-viewer.jpg)

Sign-in page with the Owner and Viewer demo accounts.

![Sign-in page](../images/login.jpg)

## 3. Architecture and implementation

| File | Role |
| --- | --- |
| `js/api.js` | `fetch` wrapper that attaches the Bearer token, converts FastAPI error bodies into readable messages, and returns to the sign-in page only on 401. |
| `js/ui.js` | HTML escaping, toasts, time and distance formatting. |
| `js/map.js` | Leaflet wrapper. It degrades to a notice when Leaflet cannot load, uses Esri World Street Map tiles, and switches to OpenStreetMap tiles after repeated tile errors. |
| `js/dashboard.js` | State, rendering, polling, and actions. |
| `js/login.js` | Sign-in flow. |
| `css/style.css` | Design tokens, layout, and responsive breakpoints at 1100, 900, and 560 px. |

The dashboard polls status and alerts together every 3 seconds with a single chained timer, so slow responses never overlap. Safe Zones refresh every 15 seconds and after each change. Relative times use the server clock from `status.server_time`, so a skewed laptop clock does not mark fresh data as stale. Every value from the server passes through `Ui.escape` before it reaches `innerHTML`. Map tooltips are escaped the same way.

Leaflet 1.9.4 loads from unpkg with Subresource Integrity hashes. Map tiles need internet access. Without it, the rest of the dashboard keeps working.

## 4. Requirements traceability

| Requirement | Status | Evidence |
| --- | --- | --- |
| Giao diện phụ huynh | Implemented | Dashboard with summary tiles, map, zone status, alerts, and device card. |
| Giao diện đăng nhập và thiết lập Safe Zone | Implemented | Sign-in page. Map-assisted create, edit, pause, and remove for owners. |
| Hiển thị trạng thái thiết bị | Implemented | Live status from `/status` every 3 s, including position, battery, freshness, and per-zone confirmed and pending state. |
| Popup và xác nhận cảnh báo | Implemented | Popup queue for unacknowledged alerts, acknowledgment from the popup or the list, and acknowledgment state from the server. |
| Bản đồ | Implemented | Leaflet map with zones, position, accuracy, and picking. |

## 5. Testing and results

Verified in Chrome against a running backend fed by `slot1/src/simulator.py`:

| Scenario | Expected | Outcome |
| --- | --- | --- |
| Owner sign in | The dashboard loads with two zones, the map, and the Owner badge. | Pass |
| Normal route replay | At NR-007 the popup reads "Left Safe Zone: HCMUT Campus", both circles turn red, and the safety tile shows "Outside all zones". At NR-016 an "Entered Safe Zone" popup appears and the campus circle turns green. | Pass |
| Acknowledge | The popup closes, the next queued alert appears, the open count drops, and the list shows "Acknowledged by you". | Pass |
| Pick on map | The banner appears, a map click fills the coordinates and draws a preview, and submit creates the zone as a gray UNKNOWN circle. | Pass |
| Escaping | A zone named `Home <script>x</script>` displays literally in the list, status card, toast, and tooltip. | Pass |
| Two-step remove | The first click turns the button into Confirm, and the second removes the zone. | Pass |
| Viewer | Same live data, an Active or Paused badge instead of controls, no create form, and the view-only note. | Pass |
| Stale data | After 60 s without fixes, the last-location tile turns amber, the device badge shows Stale, and the marker turns gray. | Pass |
| Console | No JavaScript errors. | Pass |

The backend test suite also checks that `/` serves the dashboard.

## 6. Integration guide

- **S4** is the only dependency. The dashboard calls only the documented S4 routes.
- **S5** events (`DEVICE_OFFLINE`, `STALE_LOCATION`, `LOCATION_UNCERTAIN`, `LOW_BATTERY`, `SOS`) already have labels, severity colors, popups, and acknowledgment. Publishing them through the shared alert service is enough.

## 7. Setup and running

Start the backend as described in the [backend README](../../backend/README.md), open `http://127.0.0.1:8000/`, and click a demo account.

## 8. Limitations

- Updates use 3-second polling, not WebSockets.
- No location history trail. The map shows the latest accepted fix.
- Alert state lives in backend memory and is lost on restart.
