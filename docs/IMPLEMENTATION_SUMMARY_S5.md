# CLMS — Implementation Summary (S5 Integration & Safety)

Tài liệu tổng hợp thông số kỹ thuật thực tế trích xuất trực tiếp từ codebase để đưa vào báo cáo đồ án CLMS.

---

## 1. Bảng đầy đủ API Endpoints (14 Endpoints + Static Dashboard)

| Method | Path | Xác thực & Phân quyền | Chức năng & Mã HTTP chính |
| --- | --- | --- | --- |
| `GET` | `/` | Public (StaticFiles) | Phục vụ Guardian Dashboard (`frontend/index.html`, `dashboard.html`) |
| `GET` | `/health` | Public | Kiểm tra trạng thái sống của Backend (`{"status": "ok"}`, `200`) |
| `POST` | `/api/v1/auth/login` | Public + `LoginThrottle` | Đăng nhập Guardian bằng email/password, trả Bearer JWT (`200`, sai `401`, bị khóa `429`) |
| `GET` | `/api/v1/me` | Bearer JWT | Lấy thông tin hồ sơ Guardian hiện tại (`200`, thiếu/sai token `401`) |
| `GET` | `/api/v1/me/devices` | Bearer JWT | Liệt kê các thiết bị được liên kết cùng vai trò `owner` / `viewer` (`200`) |
| `GET` | `/api/v1/devices/{device_id}/status` | Bearer JWT (`owner` / `viewer`) | Trả trạng thái thiết bị, `last_fix` (telemetry), trạng thái từng Safe Zone active và `server_time` (`200`, `403`, `404`) |
| `POST` | `/api/v1/devices/{device_id}/locations` | `X-Device-Key` (ưu tiên) hoặc `X-Device-Secret` | Nạp gói tin GPS `LocationFix`, chạy Validation (gồm chặn `(0, 0)`), Geofence Engine và `SafetyMonitor.on_location_ingested()` (`200` ACCEPTED/DUPLICATE, `422` INVALID/STALE/FUTURE/OUT_OF_ORDER, `401`, `403`, `404`) |
| `POST` | `/api/v1/devices/{device_id}/sos` | `X-Device-Key` hoặc `X-Device-Secret` | Kích hoạt sự kiện `SOS` (`CRITICAL`) tức thời (body `note`, `fix_id` tùy chọn) và đăng ký SOS Watchdog (`201`, `401`, `403`, `404`) |
| `GET` | `/api/v1/devices/{device_id}/safe-zones` | Bearer JWT (`owner` / `viewer`) | Liệt kê tất cả Safe Zone (kể cả đang tạm dừng) của thiết bị (`200`) |
| `POST` | `/api/v1/devices/{device_id}/safe-zones` | Bearer JWT (**`owner` only**) | Tạo Safe Zone mới (`201`, viewer bị chặn `403`, sai schema `422`) |
| `GET` | `/api/v1/devices/{device_id}/safe-zones/{zone_id}` | Bearer JWT (`owner` / `viewer`) | Xem chi tiết 1 Safe Zone (`200`, `404`) |
| `PATCH` | `/api/v1/devices/{device_id}/safe-zones/{zone_id}` | Bearer JWT (**`owner` only**) | Cập nhật tên/tâm/bán kính hoặc tạm dừng (`is_active`); tự reset trạng thái live của zone (`200`, `403`, `404`) |
| `DELETE` | `/api/v1/devices/{device_id}/safe-zones/{zone_id}` | Bearer JWT (**`owner` only**) | Xóa Safe Zone và dọn trạng thái geofence (`204`, `403`, `404`) |
| `GET` | `/api/v1/devices/{device_id}/alerts` | Bearer JWT (`owner` / `viewer`) | Lấy danh sách `AlertRead` kèm trạng thái ACK; hỗ trợ query `?unacknowledged_only=true\|false` (`200`) |
| `POST` | `/api/v1/devices/{device_id}/alerts/{event_id}/acknowledgment` | Bearer JWT (`owner` / `viewer`) | Xác nhận (ACK) cảnh báo; đồng thời cho phép SOS Watchdog hủy leo thang (`200`, `404`) |

---

## 2. Bảng Biến Môi Trường `.env` (Demo vs. Production CLMS)

### Backend (`backend/.env` — định nghĩa tại `backend/app/core/config.py`)

| Biến môi trường | Giá trị Demo (mặc định code) | Giá trị Production (thiết kế CLMS) | Ý nghĩa |
| --- | --- | --- | --- |
| `APP_NAME` | `CLMS` | `CLMS` | Tên ứng dụng FastAPI |
| `DATABASE_URL` | `sqlite:///./clms.db` | `sqlite:///./clms.db` *(prototype)* | Đường dẫn CSDL SQLite |
| `GEOFENCE_CONFIRMATION_FIXES` | `2` | `2` | Số fix usable liên tiếp để xác nhận chuyển `INSIDE`/`OUTSIDE` |
| `MAX_FIX_GAP_SECONDS` | `30` | `30` | Khoảng cách tối đa (giây) giữa 2 fix xác nhận liên tiếp |
| `MAX_FIX_AGE_SECONDS` | `60` | `60` | Tuổi tối đa (giây) của một fix khi nạp vào hệ thống |
| `MAX_LOCATION_ACCURACY_METERS` | `50` | `50` | Ngưỡng sai số GPS tối đa (m) để coi fix là `USABLE` |
| `STALE_LOCATION_SECONDS` | **`20.0`** | **`900.0`** (15 phút) | Ngưỡng quá hạn không có vị trí mới để bắn `STALE_LOCATION` (`WARNING`) |
| `DEVICE_OFFLINE_SECONDS` | **`45.0`** | **`1800.0`** (30 phút) | Ngưỡng mất tín hiệu hoàn toàn để bắn `DEVICE_OFFLINE` (`CRITICAL`) |
| `SAFETY_MONITOR_INTERVAL_SECONDS` | **`2.0`** | `10.0` – `30.0` | Chu kỳ quét nền của `SafetyMonitor.run_forever()` |
| `LOW_BATTERY_THRESHOLD` | `20.0` | `20.0` | Ngưỡng pin yếu (%) kích hoạt `LOW_BATTERY` (`WARNING`) |
| `LOW_BATTERY_RECOVERY_THRESHOLD` | `25.0` | `25.0` | Ngưỡng hồi pin (%) để reset hysteresis, chống spam quanh 20% |
| `SOS_WATCHDOG_TIMEOUT_SECONDS` | **`15.0`** | **`60.0`** (1 phút) | Thời gian chờ phụ huynh ACK SOS trước khi leo thang Mock SMS Fallback |
| `SOS_FALLBACK_PHONE` | `+84901234567` | SĐT phụ huynh thực tế (E.164) | Số điện thoại nhận SMS fallback khi SOS không được xác nhận |
| `JWT_SECRET_KEY` | `dev-secret-change-me-32-bytes-minimum` | Chuỗi bí mật ngẫu nhiên `>= 32` byte | Khóa ký JWT (`HS256`) |
| `JWT_ALGORITHM` | `HS256` | `HS256` | Thuật toán ký JWT |
| `JWT_EXPIRE_MINUTES` | `1440` (24 giờ) | `60` – `1440` | Thời hạn phiên đăng nhập Guardian |
| `DEVICE_INGEST_SECRET` | `dev-ingest-secret` | Tắt (để rỗng) / dùng per-device key | Shared secret dự phòng cho `X-Device-Secret` |
| `LOGIN_MAX_ATTEMPTS` | `5` | `5` | Số lần sai mật khẩu tối đa trước khi khóa tạm thời (`429`) |
| `LOGIN_LOCKOUT_SECONDS` | `300` (5 phút) | `300` – `900` | Thời gian khóa đăng nhập sau khi vượt `LOGIN_MAX_ATTEMPTS` |

### Ingestion Client (`slot1/.env` — định nghĩa tại `slot1/.env.example`)

| Biến môi trường | Giá trị Demo | Giá trị Production | Ý nghĩa |
| --- | --- | --- | --- |
| `TARGET_ENDPOINT` | `http://localhost:8000/api/v1/devices/{device_id}/locations` | `https://<domain>/api/v1/devices/{device_id}/locations` | URL endpoint nhận `LocationFix` |
| `DEVICE_ID` | `D001` | Mã thiết bị thực tế | Định danh thiết bị gửi lên |
| `DEVICE_KEY` | `clms-demo-d001-device-key` | Key sinh bằng `scripts.issue_device_key` | Per-device key gửi qua header `X-Device-Key` |
| `DEVICE_INGEST_SECRET` | *(rỗng)* | *(rỗng)* | Secret dự phòng khi không dùng `DEVICE_KEY` |
| `SEND_INTERVAL_SEC` | `1.5` | `5.0` – `15.0` | Chu kỳ gửi fix của Simulator / Arduino Reader |
| `ARDUINO_DEFAULT_ACCURACY_M` | `10.0` *(để rỗng = `None`)* | `10.0` – `15.0` (hoặc lấy trực tiếp từ GPS module) | Độ chính xác GPS mặc định cho `arduino_cloud_reader.py` để Geofence Engine có thể phân loại thay vì `UNCERTAIN` |
| `ARDUINO_CLIENT_ID` / `SECRET` / `THING_ID` / `VARIABLE_NAME` | Giá trị tài khoản Arduino IoT Cloud (`Gps`) | Thông tin OAuth2 & Thing thật | Xác thực và đọc biến tọa độ từ Arduino Cloud |

---

## 3. Luồng xử lý dữ liệu End-to-End hiện tại (S1 → S4 → S2 → S5 → S3)

```mermaid
flowchart LR
    S1["S1: CSV Simulator / Arduino Cloud Reader"] -->|"POST /locations + X-Device-Key<br/>hoặc POST /sos"| S4["S4: Auth & REST API<br/>(devices.py, dependencies.py)"]
    S4 -->|"LocationPayload"| Val["S2+S5 Validator<br/>(schema, age, chặn (0,0))"]
    Val -->|"ACCEPTED"| Geo["S2: Geofence Engine<br/>(Haversine + Accuracy + 2-fix State Machine)"]
    Val -->|"INVALID / STALE / FUTURE (422)"| Clear["Xóa pending confirmation<br/>KHÔNG cập nhật telemetry"]
    Geo -->|"GEOFENCE_EXIT / ENTER"| Alerts["AlertService + AcknowledgmentService<br/>(in-memory)"]
    S4 -->|"refreshes_location = True"| Tel["TelemetryService<br/>(last_fix + received_at)"]
    S4 -->|"on_location_ingested / trigger_sos"| S5["S5: SafetyMonitor<br/>(Low Battery hysteresis, SOS,<br/>Background Watchdog mỗi 2s)"]
    Tel -.->|"all_latest()"| S5
    S5 -->|"STALE_LOCATION / DEVICE_OFFLINE<br/>LOW_BATTERY / SOS / SOS_ESCALATED"| Alerts
    S3["S3: Guardian Dashboard<br/>(Leaflet + Vanilla JS)"] -->|"Bearer JWT polling mỗi 3s<br/>GET /status, GET /alerts"| S4
    S3 -->|"POST /alerts/{id}/acknowledgment"| Alerts
    Alerts -.->|"kiểm tra ACK hủy leo thang"| S5
```

**Tóm tắt 5 chặng xử lý:**
1. **Thu thập & Nạp (S1 → S4):** `simulator.py` hoặc `arduino_cloud_reader.py` chuẩn hóa bản tin theo `LocationFix` (có hỗ trợ `ARDUINO_DEFAULT_ACCURACY_M`) và gửi qua HTTP `POST /api/v1/devices/{device_id}/locations` (hoặc kích hoạt khẩn cấp qua `POST /sos`) kèm `X-Device-Key`.
2. **Xác thực & Kiểm tra hợp lệ (S4 + S2 + S5):** `require_device_source` xác thực khóa thiết bị; `validate_location()` kiểm tra schema Pydantic (`extra="forbid"`), độ trễ thời gian và **từ chối tọa độ Null Island `(0, 0)`** (`422 INVALID`), bảo đảm dữ liệu lỗi không làm sai lệch `telemetry` và tự xóa `pending` của geofence.
3. **Đánh giá Geofence (S2):** `LocationService.process_location()` tính khoảng cách Haversine kết hợp `accuracy_m` và áp dụng máy trạng thái xác nhận 2 fix liên tiếp (`ZoneState.observe`), chỉ phát `GEOFENCE_EXIT` / `GEOFENCE_ENTER` khi đã xác nhận chắc chắn.
4. **Giám sát An toàn & Chịu lỗi (S5):**
   - **Tức thời trên luồng nạp (`on_location_ingested` / `trigger_sos`):** phát `LOW_BATTERY` có hysteresis (`20%` kích hoạt, `25%` reset) và phát `SOS` (`CRITICAL`) ngay lập tức không chờ 2 fix, đồng thời đăng ký vào SOS Watchdog.
   - **Định kỳ nền (`SafetyMonitor.run_forever()` trong FastAPI lifespan):** mỗi `2s` gọi `check_once()` phát hiện `STALE_LOCATION` (`>= 20s`), `DEVICE_OFFLINE` (`>= 45s`) kèm nhãn `"Geofence status unverified"`, và kiểm tra SOS Watchdog — hủy leo thang nếu đã ACK hoặc ghi log `[MOCK_SMS_FALLBACK]` + phát `sos-escalated-...` sau `15s` chưa ACK. Toàn bộ cơ chế chống trùng theo `event_id` tránh lặp popup và tránh lỗi `ValueError` của `AlertService`.
5. **Hiển thị & Phản hồi (S3):** Guardian Dashboard poll `/status` và `/alerts` mỗi 3 giây bằng Bearer JWT, cập nhật bản đồ Leaflet, thẻ trạng thái và hàng đợi popup cảnh báo cho phép Guardian bấm **Acknowledge**.

---

## 4. Tổng kết Kiểm thử Tự động (`117 passed`)

Chạy bằng lệnh `cd backend && ../.venv/bin/python -m pytest -q`:

| File kiểm thử | Nhóm chức năng / Module | Số test cases | Kết quả |
| --- | --- | ---: | :---: |
| `backend/tests/test_validation.py` | S2 + S5: Schema `LocationFix`, chuẩn hóa UTC, biên thời gian, **chặn Null Island `(0, 0)`** | 31 | PASS |
| `backend/tests/test_geofence.py` | S2: Phân loại `INSIDE`/`OUTSIDE`/`UNCERTAIN`, xác nhận 2 fix, gap/age, cô lập thiết bị/zone | 27 | PASS |
| `backend/tests/test_security.py` | S4: RBAC Owner/Viewer, device key, login lockout (`429`), telemetry mới nhất, security headers | 13 | PASS |
| `backend/tests/test_safe_zones.py` | S2 + S4: CRUD Safe Zone, ràng buộc hình học, FK rollback, reset trạng thái khi sửa zone | 11 | PASS |
| `backend/tests/test_distance.py` | S2: Công thức Haversine (khoảng cách 0, kinh/vĩ tuyến, đối cực) | 8 | PASS |
| `backend/tests/test_slot5_safety.py` | **S5 (mới):** `STALE_LOCATION`, `DEVICE_OFFLINE`, `LOW_BATTERY` hysteresis, `SOS` qua `/locations` & `/sos`, SOS Watchdog (ACK hủy leo thang & quá hạn `MOCK_SMS_FALLBACK`), HTTP ACK | 8 | PASS |
| `backend/tests/test_api.py` | S4: Luồng API đăng nhập, trạng thái, bảo vệ endpoint không có token / sai secret | 5 | PASS |
| `backend/tests/test_auth.py` | S4: Hash mật khẩu, JWT round-trip, xác thực & ủy quyền thiết bị | 5 | PASS |
| `backend/tests/test_slot1_ingestion.py` | S1 + S2 + S4 + S5: Replay 4 dataset S1 qua HTTP + **kiểm chứng `(0, 0)` trả `422`, bảo toàn telemetry & xóa pending** | 5 | PASS |
| `backend/tests/test_integration.py` | S2 + S4: Khởi động FastAPI/DB, replay CSV mẫu, deduplication & cursor | 4 | PASS |
| **Tổng cộng** | **Toàn hệ thống S1–S5** | **117** | **117/117 PASS** |
