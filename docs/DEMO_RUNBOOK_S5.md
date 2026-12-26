# CLMS — E2E Demo Runbook (S1–S5 Integrated)

Tài liệu hướng dẫn chạy demo end-to-end toàn hệ thống CLMS (kết hợp kịch bản gốc S1–S4 và các kịch bản Safety & Fault Tolerance của S5) để quay video demo và chụp ảnh báo cáo.

> **Lưu ý vận hành:**
> - Chạy **đúng 1 worker** backend (`uvicorn app.main:app`) vì trạng thái geofence, telemetry, alerts và SOS Watchdog nằm trong RAM.
> - Không chạy `slot1/src/mock_receiver.py` cùng lúc với Backend (trùng port `8000`).
> - Để xem log `INFO` của `[SOS_WATCHDOG]` rõ ràng trên Terminal 1, các lệnh bên dưới vẫn giữ nguyên mặc định Uvicorn; riêng log `[SOS_WATCHDOG][MOCK_SMS_FALLBACK]` ở mức `WARNING` luôn tự động in ra terminal.

---

## 0. Chuẩn bị môi trường & Khởi chạy hệ thống

### Cài đặt 1 lần (từ thư mục gốc repo)
```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt -r slot1/requirements.txt
cp slot1/.env.example slot1/.env
```

### Terminal 1 — Seed Database & Khởi chạy Backend + Dashboard
```sh
cd backend
../.venv/bin/python -m scripts.seed_data
../.venv/bin/python -m uvicorn app.main:app
```

- Mở trình duyệt tại: <http://127.0.0.1:8000/>
- Nhấn chip **Owner** (`parent@demo.com` / `Demo1234!`) và đăng nhập.
- **Ảnh chụp 1:** Trang đăng nhập + Dashboard ban đầu hiển thị 2 Safe Zone (*School* và *HCMUT Campus*) ở trạng thái `UNKNOWN`.
- Swagger UI (dùng khi cần minh họa API): <http://127.0.0.1:8000/docs>

*(Từ bước này trở đi, mở **Terminal 2** và đứng sẵn tại thư mục `slot1/` cho các lệnh simulator).*

```sh
cd slot1
```

---

## Phần A — Luồng cốt lõi & Bảo mật (S1–S4)

### Bước A1: Di chuyển ra khỏi & quay lại Safe Zone (Two-Fix Confirmation)
```sh
../.venv/bin/python src/simulator.py --file data/test_normal_route.csv --interval 1.5
```
**Quan sát & quay demo:**
1. `NR-001` và `NR-002`: xác nhận `INSIDE` *HCMUT Campus* âm thầm (không bắn alert), vòng tròn chuyển màu xanh lá.
2. `NR-006`: thẻ *Zone status* hiện `Confirming outside (1 fix)` — chưa bắn cảnh báo ngay để chống nhiễu.
3. `NR-007`: terminal in `events=GEOFENCE_EXIT(HCMUT Campus)`. Dashboard bật popup **WARNING**, vòng tròn chuyển đỏ, ô *Safety status* hiện `Outside all zones`. → **Bấm Acknowledge** (chụp ảnh popup).
4. `NR-016`: terminal in `events=GEOFENCE_ENTER(HCMUT Campus)`. Dashboard bật popup **INFO**, vòng tròn chuyển xanh lá trở lại. Tổng cộng chỉ có đúng 1 exit và 1 entry.

### Bước A2: Chống spam khi nhiễu GPS quanh biên (Border Jitter)
```sh
../.venv/bin/python src/simulator.py --file data/test_border_jitter.csv --interval 1 --fresh-ids
```
**Quan sát & quay demo:**
- Thiết bị dao động 195–206 m quanh biên 200 m với `accuracy_m = 5.0` → vòng tròn sai số chạm biên nên mọi fix được phân loại `UNCERTAIN`, **0 cảnh báo giả** được sinh ra.

### Bước A3: Quản lý Safe Zone (Owner) & Phân quyền (Viewer)
1. Trên Dashboard (đang là **Owner**):
   - Bấm **Pick center on map**, chấm 1 điểm gần thiết bị, đặt tên `Home`, bấm **Add Safe Zone** (vòng xám `UNKNOWN`).
   - Gạt công tắc **Pause** để thấy vòng chuyển nét đứt, sau đó bấm **Remove → Confirm** để xóa.
2. Bấm **Sign out** → đăng nhập chip **Viewer** (`viewer@demo.com` / `Viewer1234!`):
   - Dữ liệu live giống Owner nhưng ẩn form tạo/sửa/xóa Safe Zone và hiện ghi chú view-only.
   - *(Tùy chọn Swagger)*: thử `POST /api/v1/devices/D001/safe-zones` với token Viewer → trả `403 Forbidden`.
3. Bấm **Sign out** và **đăng nhập lại tài khoản Owner** (`parent@demo.com` / `Demo1234!`) để tiếp tục Phần B.

### Bước A4: Kiểm tra bảo mật (Device Key 401 & Brute-force Lockout 429)
Chạy trên Terminal 2 (sử dụng `viewer@demo.com` để không khóa tài khoản `parent@demo.com` đang demo):
```sh
# 1) Sai X-Device-Key -> kỳ vọng 401
curl -s -o /dev/null -w "Wrong Device Key -> HTTP %{http_code}\n" \
  -X POST http://127.0.0.1:8000/api/v1/devices/D001/locations \
  -H "Content-Type: application/json" \
  -H "X-Device-Key: wrong-key" \
  -d '{"fix_id":"SEC-X1","device_id":"D001","latitude":10.773,"longitude":106.659,"timestamp":"2026-12-06T10:00:00+07:00"}'

# 2) Sai mật khẩu 6 lần liên tiếp -> kỳ vọng 401 401 401 401 401 429
for i in 1 2 3 4 5 6; do
  curl -s -o /dev/null -w "%{http_code} " \
    -X POST http://127.0.0.1:8000/api/v1/auth/login \
    -H "Content-Type: application/json" \
    -d '{"email":"viewer@demo.com","password":"wrong"}'
done; echo
```
**Kỳ vọng:** `Wrong Device Key -> HTTP 401` và `401 401 401 401 401 429`.

---

## Phần B — Spotlight S5: Safety, Fault Tolerance & Watchdog

> **Mẹo quay video:** Trước Phần B, có thể nhấn **Acknowledge** hết các alert cũ ở Phần A để danh sách Open alerts về `0`, giúp các popup S5 hiện lên nổi bật nhất.

### Bước B1: Chặn GPS lỗi & Null Island `(0, 0)` (Invalid / Stale Data)
```sh
../.venv/bin/python src/simulator.py --file data/test_invalid_stale.csv --interval 1 --raw --fresh-ids
```
**Quan sát & quay demo:**
- `IS-001` và `IS-012`: `[OK 200] backend=ACCEPTED`.
- **`IS-002` `(0, 0)`**: trả **`[FAIL 422] backend=INVALID`** — Backend từ chối tọa độ Null Island (GPS no-fix), **marker trên bản đồ KHÔNG nhảy về `(0, 0)`** và xóa pending confirmation.
- `IS-003`..`IS-008` (ngoài miền, thiếu, không phải số): `[FAIL 422] backend=INVALID`.
- `IS-009`..`IS-011` (timestamp cũ): `[FAIL 422] backend=OUT_OF_ORDER`.

### Bước B2: Low Battery Hysteresis + SOS từ CSV (có ACK kịp thời)
```sh
../.venv/bin/python src/simulator.py --file data/test_s5_safety_battery_sos.csv --interval 1.5 --fresh-ids
```
**Quan sát & quay demo:**
1. `S5B-001`, `S5B-002` (pin `35%`): ổn định trong *HCMUT Campus*, không có alert pin.
2. `S5B-003` (pin `19% <= 20%`): bật đúng **1** cảnh báo `LOW_BATTERY` (`WARNING`), ô Battery chuyển đỏ.
3. `S5B-004` (`16%`), `S5B-005` (`14%`): **không spam** thêm alert `LOW_BATTERY`.
4. `S5B-006` (pin sạc lại `28% >= 25%`): reset cờ hysteresis (không sinh alert).
5. `S5B-007` (pin tụt lại `18%`): bật `LOW_BATTERY` lần 2 (chứng minh hysteresis hoạt động hai chiều).
6. `S5B-008` (`sos=true`): bật **ngay lập tức** popup **`SOS` (`CRITICAL`)** mà không cần chờ 2 fix; ô *Safety status* đổi đỏ `"SOS reported"`, marker đổi đỏ.
7. **Bấm Acknowledge cho alert SOS trong vòng < 15 giây**:
   - Đợi thêm ~20 giây để chứng minh **KHÔNG** có popup `SOS ESCALATED` nào xuất hiện (Watchdog đã hủy leo thang sau khi nhận ACK).

### Bước B3: SOS qua API + SOS Watchdog & Mock SMS Fallback (KHÔNG ACK)
Chạy lệnh `curl` trên Terminal 2 để mô phỏng nút SOS cứng trên thiết bị trẻ em:
```sh
curl -i -X POST http://127.0.0.1:8000/api/v1/devices/D001/sos \
  -H "Content-Type: application/json" \
  -H "X-Device-Key: clms-demo-d001-device-key" \
  -d '{"note":"Emergency button pressed on child device"}'
```
**Quan sát & quay demo:**
1. Terminal 2 nhận **`HTTP/1.1 201 Created`** cùng JSON `AlertEvent` (`event_type: "SOS"`, `severity: "CRITICAL"`, kèm tọa độ mới nhất).
2. Dashboard bật popup đỏ **`CRITICAL alert — SOS`**.
3. **KHÔNG bấm Acknowledge** (giữ nguyên popup hoặc bấm *Later*) và **đợi 15 giây** (`SOS_WATCHDOG_TIMEOUT_SECONDS=15.0`).
4. Sau 15 giây:
   - **Terminal 1 (Backend)** in log `WARNING` nổi bật:
     ```
     WARNING:app.safety.monitor:[SOS_WATCHDOG][MOCK_SMS_FALLBACK] Unacknowledged SOS sos-D001-... for D001 after 15s -> Simulated SMS sent to +84901234567 with last known coordinates (10.773080, 106.659180)
     ```
   - **Dashboard** bật popup leo thang:
     `SOS ESCALATED (Unacknowledged > 15s): Mock SMS fallback sent to +84901234567. Last coords: (10.773080, 106.659180)`
   - Chụp ảnh màn hình **cả Terminal 1 và Popup leo thang** cho báo cáo, sau đó bấm **Acknowledge**.

### Bước B4: Mất tín hiệu & Dữ liệu cũ (Stale Location → Device Offline)
```sh
../.venv/bin/python src/simulator.py --file data/test_s5_signal_loss.csv --interval 1.5 --fresh-ids
```
**Quan sát & quay demo:**
1. Simulator gửi 3 fix hợp lệ trong *HCMUT Campus* (`S5L-001`..`S5L-003`) rồi kết thúc (mô phỏng thiết bị mất sóng / hết pin đột ngột).
2. **Đợi ~20 giây** (`STALE_LOCATION_SECONDS=20.0`):
   - Dashboard bật popup **`WARNING — Location is stale`** với nội dung ghi rõ số giây đã trôi qua, vị trí cuối, `accuracy_m` và **`"Geofence status unverified."`** (chỉ bắn đúng 1 lần, không spam ở các vòng quét sau).
3. **Đợi đủ ~45 giây** kể từ fix cuối (`DEVICE_OFFLINE_SECONDS=45.0`):
   - Dashboard bật popup **`CRITICAL — Device offline`** với thông báo mất kết nối và **`"Geofence status unverified."`**.
   - Bấm **Acknowledge** để xác nhận cảnh báo.

---

## Bước chốt: Demo Arduino thật (tùy chọn) & Chạy bộ Automated Tests

### Chạy Arduino Cloud Reader thật (nếu kết nối điện thoại / mạch thật)
Đảm bảo trong `slot1/.env` đã điền credentials Arduino Cloud và có dòng `ARDUINO_DEFAULT_ACCURACY_M=10.0` (để Geofence Engine không đánh `UNCERTAIN` do thiếu `accuracy_m`):
```sh
cd slot1
../.venv/bin/python src/arduino_cloud_reader.py --interval 1.5
```

### Chạy toàn bộ bộ test tự động (117 tests)
```sh
cd backend
../.venv/bin/python -m pytest -q
```
**Kết quả kỳ vọng:** `117 passed`.
