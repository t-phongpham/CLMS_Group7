# BÁO CÁO BÀN GIAO MODULE SLOT 1 – GPS, IoT & DATA SIMULATION

Tài liệu bàn giao module **Slot 1 (S1)** đã được chuẩn hóa **khớp 100% với `docs/backend-contract.md` của Slot 2 (S2)** và sẵn sàng tích hợp với **Slot 4 (S4 – Authenticated Ingestion)** và **Người 5 (S5 – QA / Safety & Freshness)**.

---

## 1. Kiến trúc luồng dữ liệu Slot 1

Slot 1 cung cấp **2 nguồn phát dữ liệu GPS** chuẩn hóa về cùng một schema **`LocationFix`** (`extra="forbid"`, đúng 8 trường của `backend/app/schemas/location.py`):

1. **Nguồn thật (IoT – Arduino Cloud):** Điện thoại chạy ứng dụng **Arduino IoT Remote** cập nhật biến `Gps` trên Thing `ABC Thing` dạng `{"lat":"10.773","lon":"106.659"}`. Script `slot1/src/arduino_cloud_reader.py` xác thực OAuth2, đọc biến `Gps`, chuyển `lat/lon -> latitude/longitude`, tạo `fix_id` duy nhất và gửi `HTTP POST` tới endpoint ingestion.
2. **Nguồn giả lập (CSV/Excel Simulator):** Script `slot1/src/simulator.py` đọc các bộ dữ liệu `.csv`/`.xlsx`, tự động cập nhật `timestamp` thời gian thực (ISO-8601 +07:00, độ chính xác millisecond tăng nghiêm ngặt; hoặc giữ nguyên khi `keep_timestamp=true`) và đẩy lần lượt theo chu kỳ cấu hình.
3. **Mock Receiver (`slot1/src/mock_receiver.py`):** Server FastAPI nhẹ chạy ở port `8000`, mở route `POST /api/v1/devices/{device_id}/locations` (và alias `POST /api/gps`) để test độc lập khi S4 chưa dựng route ingestion.

```mermaid
flowchart LR
    Phone["Điện thoại\n(Arduino IoT Remote)"] -->|Biến Gps| Cloud["Arduino Cloud\n(ABC Thing)"]
    Cloud -->|OAuth2 Polling| Reader["slot1/src/arduino_cloud_reader.py"]
    CSV["slot1/data/*.csv / .xlsx"] -->|Đọc từng dòng| Sim["slot1/src/simulator.py"]
    Reader -->|POST LocationFix| Target["S4 Route / S2 Backend\n(hoặc slot1/src/mock_receiver.py)"]
    Sim -->|POST LocationFix| Target
```

---

## 2. Chi tiết API Contract khớp Slot 2 & Slot 4

- **Endpoint mặc định:** `POST http://localhost:8000/api/v1/devices/{device_id}/locations` *(cấu hình qua `TARGET_ENDPOINT` trong `.env` hoặc cờ `--endpoint`, tự động thay thế `{device_id}`)*.
- **Header:** `Content-Type: application/json`

### 2.1. Schema JSON `LocationFix` (khớp `backend/app/schemas/location.py`, `extra="forbid"`)

| Trường | Kiểu dữ liệu | Bắt buộc | Mô tả |
| :--- | :--- | :---: | :--- |
| `fix_id` | `string` | Có | Mã định danh duy nhất cho mỗi lần đo (VD: `NR-001`, `ARD-A1B2C3D4E5`). |
| `device_id` | `string` | Có | Mã thiết bị đã đăng ký trong Slot 2 (mặc định `D001` khớp `seed_data.py`). |
| `latitude` | `float` | Có | Vĩ độ hợp lệ trong `[-90, 90]`. |
| `longitude` | `float` | Có | Kinh độ hợp lệ trong `[-180, 180]`. |
| `timestamp` | `string` (ISO-8601) | Có | Thời điểm đo có múi giờ (`+07:00`, millisecond tăng nghiêm ngặt; S2 tự convert sang UTC). |
| `accuracy_m` | `float \| null` | Không | Sai số GPS ước lượng (m, `>= 0`). CSV mặc định `5.0`; Arduino Cloud gửi `null` nếu thiết bị không báo. |
| `battery` | `float \| null` | Không | Phần trăm pin (`0..100`), gửi `null` nếu không có. |
| `sos` | `bool \| null` | Không | Cờ khẩn cấp (`true`/`false`), gửi `null` nếu không có. |

### 2.2. Ví dụ Payload chuẩn

**Từ CSV Simulator:**
```json
{
  "fix_id": "NR-001",
  "device_id": "D001",
  "latitude": 10.773,
  "longitude": 106.659,
  "timestamp": "2026-12-03T16:10:00.123+07:00",
  "accuracy_m": 5.0,
  "battery": 98.0,
  "sos": false
}
```

**Từ Arduino Cloud:**
```json
{
  "fix_id": "ARD-9F3C1A2B4D",
  "device_id": "D001",
  "latitude": 10.773,
  "longitude": 106.659,
  "timestamp": "2026-12-03T16:10:01.625+07:00",
  "accuracy_m": null,
  "battery": null,
  "sos": null
}
```

### 2.3. Kiểm thử dữ liệu lỗi & stale (`--raw`)

Khi chạy `python src/simulator.py --file data/test_invalid_stale.csv --raw`, Slot 1 gửi nguyên payload lỗi để Slot 2 (`validate_location` / `process_location`) và Người 5 test bắt lỗi:
- Tọa độ `(0, 0)`, `latitude=999`, `longitude=-250`, thiếu `latitude`/`longitude`, chuỗi không phải số (`"abc"`, `"not_a_number"`).
- Dữ liệu `stale` (`keep_timestamp=true`) cũ hơn hiện tại > 15 phút (vượt ngưỡng `MAX_FIX_AGE_SECONDS=60` của Slot 2).

---

## 3. Hướng dẫn cài đặt & chạy lệnh

Chạy các lệnh sau từ thư mục `slot1/`:

```bash
cd slot1
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

### 3.1. Chạy Mock Receiver (Terminal 1)

```bash
python src/mock_receiver.py
```

### 3.2. Chạy CSV/Excel Simulator (Terminal 2)

```bash
# 1. Lộ trình đi ra ngoài Safe Zone (> 300m) rồi quay về
python src/simulator.py --file data/test_normal_route.csv --interval 1.5

# 2. Dao động sát biên 200m (test chống spam cảnh báo / 2-fix confirmation của S2)
python src/simulator.py --file data/test_border_jitter.csv --interval 1.0

# 3. Đứng yên tại tâm Safe Zone
python src/simulator.py --file data/test_stationary.csv --interval 1.0

# 4. Gửi nguyên dữ liệu lỗi & stale cho S2/S5 test bắt lỗi
python src/simulator.py --file data/test_invalid_stale.csv --interval 1.0 --raw

# 5. Lọc bỏ dữ liệu lỗi & stale (> 60s) ngay tại Slot 1
python src/simulator.py --file data/test_invalid_stale.csv --interval 1.0 --strict-filter
```

### 3.3. Chạy Arduino Cloud Reader

```bash
# Điền ARDUINO_CLIENT_ID, ARDUINO_CLIENT_SECRET, ARDUINO_THING_ID vào .env trước
python src/arduino_cloud_reader.py --once
python src/arduino_cloud_reader.py
```

### 3.4. Gửi vào backend thật (S2 + S4)

Backend thật cũng chạy ở port 8000 nên **không** bật `mock_receiver.py` cùng lúc. File `.env.example` đã có sẵn khóa thiết bị demo `DEVICE_KEY=clms-demo-d001-device-key` (được tạo bởi `python -m scripts.seed_data` trong `backend/`). Simulator và Arduino reader gửi khóa này qua header `X-Device-Key`.

```bash
python src/simulator.py --file data/test_normal_route.csv --interval 1.5
python src/simulator.py --file data/test_normal_route.csv --interval 1.5 --fresh-ids
python src/arduino_cloud_reader.py --device-key clms-demo-d001-device-key
```

- Mỗi dòng in thêm `backend=<status>` và các sự kiện sinh ra, ví dụ `backend=ACCEPTED events=GEOFENCE_EXIT(HCMUT Campus)`.
- Dữ liệu lỗi bị trả về `422` kèm `backend=INVALID` hoặc `backend=OUT_OF_ORDER` và lý do.
- Backend nhớ `fix_id` suốt vòng đời process. Muốn phát lại cùng một file mà không restart backend thì thêm `--fresh-ids`.
- Seed backend có Safe Zone **HCMUT Campus** (tâm `10.7730, 106.6590`, bán kính `200m`) khớp với 4 bộ dữ liệu bên dưới.

---

## 4. Mô tả 4 bộ dữ liệu kiểm thử trong `slot1/data/`

Quanh khu vực **ĐH Bách Khoa TP.HCM** (Safe Zone giả lập tâm `10.7730, 106.6590`, bán kính `200m`, `device_id=D001`, `accuracy_m=5.0`):

| File | Số dòng | Kịch bản mô phỏng | Mục đích kiểm thử (S2 & S5) |
| :--- | :---: | :--- | :--- |
| `slot1/data/test_normal_route.csv` | 20 | Đi từ tâm (0m) ra hướng Lý Thường Kiệt / Sư Vạn Hạnh (~375m) rồi quay về tâm (0m). | Kiểm tra `GEOFENCE_EXIT` và `GEOFENCE_ENTER` sau xác nhận 2 fix liên tiếp. |
| `slot1/data/test_border_jitter.csv` | 20 | Dao động sát biên 200m (luân phiên ~195m–198m và ~202m–206m). | Kiểm tra cơ chế chống spam cảnh báo / confirmation & accuracy overlap của S2. |
| `slot1/data/test_stationary.csv` | 15 | Đứng yên tại tâm `10.7730, 106.6590` với nhiễu GPS < 2m. | Kiểm tra ổn định, không phát cảnh báo giả. |
| `slot1/data/test_invalid_stale.csv` | 12 | 2 điểm hợp lệ đối chứng, 7 điểm tọa độ lỗi, 3 điểm `stale` cũ hơn > 15 phút. | Kiểm tra `--strict-filter` của S1 và `INVALID`/`STALE` của S2/S5 (`--raw`). |

---

## 5. Kịch bản quay video demo Slot 1 (2–3 phút)

1. **Cảnh 1 (20s):** Giới thiệu cấu trúc `slot1/` và sự tương thích 100% với `LocationFix` trong `docs/backend-contract.md`.
2. **Cảnh 2 (30s):** Chia đôi terminal chạy `mock_receiver.py` và `simulator.py --file data/test_normal_route.csv --interval 0.8`, chỉ rõ `schema=S2_OK` và chuyển trạng thái `IN_SAFE_ZONE -> OUT_OF_SAFE_ZONE -> IN_SAFE_ZONE`.
3. **Cảnh 3 (45s):** Chạy `test_border_jitter.csv` và `test_invalid_stale.csv` (so sánh `--raw` gửi nguyên lỗi vs `--strict-filter` tự lọc bỏ 10/12 dòng).
4. **Cảnh 4 (45s):** Mở **Arduino IoT Remote** trên điện thoại, chạy `python src/arduino_cloud_reader.py --once` rồi polling liên tục để thấy tọa độ thật được chuyển hóa sang `LocationFix` gửi về receiver.
