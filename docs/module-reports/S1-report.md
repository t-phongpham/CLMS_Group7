# BÁO CÁO BÀN GIAO MODULE SLOT 1 – GPS, IoT & DATA SIMULATION

Tài liệu này dùng để bàn giao module **Slot 1** cho **Slot 2 (Backend / Safe Zone & Alert Engine)** và **Người 5 (QA / Kiểm thử tích hợp)**.

---

## 1. Kiến trúc luồng dữ liệu Slot 1

Slot 1 cung cấp **2 nguồn phát dữ liệu GPS** độc lập nhưng chuẩn hóa về **cùng một JSON Schema** trước khi gửi qua `HTTP POST` tới Backend của Slot 2:

1. **Nguồn thật (IoT – Arduino Cloud):** Điện thoại chạy ứng dụng **Arduino IoT Remote** cập nhật biến `Gps` trên Thing `ABC Thing` dạng `{"lat":"10.773","lon":"106.659"}`. Script `src/arduino_cloud_reader.py` xác thực OAuth2, đọc biến `Gps`, parse sang `float`, kiểm tra tọa độ hợp lệ và gửi về Slot 2.
2. **Nguồn giả lập (CSV/Excel Simulator):** Script `src/simulator.py` đọc các kịch bản kiểm thử từ `.csv`/`.xlsx`, tự động cập nhật `timestamp` thời gian thực (hoặc giữ nguyên khi `keep_timestamp=true`) và đẩy lần lượt từng điểm theo chu kỳ cấu hình.
3. **Mock Receiver (`src/mock_receiver.py`):** Server HTTP nhẹ (FastAPI) chạy ở port `8000` để Slot 1 tự kiểm thử độc lập khi Backend Slot 2 chưa sẵn sàng.

```mermaid
flowchart LR
    Phone["Điện thoại\n(Arduino IoT Remote)"] -->|Cập nhật biến Gps| Cloud["Arduino Cloud\n(ABC Thing)"]
    Cloud -->|OAuth2 Polling| Reader["src/arduino_cloud_reader.py"]
    CSV["data/*.csv / .xlsx"] -->|Đọc từng dòng| Sim["src/simulator.py"]
    Reader -->|POST /api/gps\nsource: arduino_cloud| Target["Backend Slot 2\n(hoặc src/mock_receiver.py)"]
    Sim -->|POST /api/gps\nsource: csv_simulator| Target
```

---

## 2. Chi tiết API Contract (`POST /api/gps`) gửi cho Slot 2

- **Method & Endpoint mặc định:** `POST http://localhost:8000/api/gps` *(cấu hình được qua biến `TARGET_ENDPOINT` trong `.env` hoặc cờ `--endpoint`)*.
- **Header:** `Content-Type: application/json`

### 2.1. Schema JSON chuẩn hóa

| Trường | Kiểu dữ liệu | Bắt buộc | Mô tả |
| :--- | :--- | :---: | :--- |
| `device_id` | `string` | Có | Mã định danh thiết bị (mặc định `abc-phone-01`). |
| `lat` | `float` | Có | Vĩ độ hợp lệ trong `[-90, 90]`, không cùng bằng `0` với `lon`. |
| `lon` | `float` | Có | Kinh độ hợp lệ trong `[-180, 180]`, key thống nhất là `lon`. |
| `timestamp` | `string` (ISO-8601) | Có | Thời điểm ghi nhận theo múi giờ Việt Nam (`+07:00`). |
| `source` | `string` | Có | Nguồn dữ liệu: `"arduino_cloud"` hoặc `"csv_simulator"`. |

### 2.2. Ví dụ Payload hợp lệ

**Từ Arduino Cloud:**
```json
{
  "device_id": "abc-phone-01",
  "lat": 10.773,
  "lon": 106.659,
  "timestamp": "2026-12-03T13:15:00+07:00",
  "source": "arduino_cloud"
}
```

**Từ CSV/Excel Simulator:**
```json
{
  "device_id": "abc-phone-01",
  "lat": 10.77368,
  "lon": 106.66089,
  "timestamp": "2026-12-03T13:15:02+07:00",
  "source": "csv_simulator"
}
```

### 2.3. Lưu ý xử lý phía Slot 2 (khi test `--raw`)

Khi Người 5 chạy `src/simulator.py --file data/test_invalid_stale.csv --raw`, Slot 1 sẽ **cố tình gửi nguyên dữ liệu lỗi** để Slot 2 kiểm chứng tầng validate:
- `lat: 0, lon: 0` (GPS chưa fix)
- `lat: 999` hoặc `lon: -250` (ngoài phạm vi tọa độ địa lý)
- `lat: null` hoặc `lon: null` (thiếu giá trị)
- `lat: "abc"` hoặc `lon: "not_a_number"` (sai kiểu dữ liệu)
- `timestamp` cũ hơn hiện tại trên 15 phút (`stale data`)

**Kỳ vọng phản hồi từ Slot 2:**
- Payload hợp lệ: trả về HTTP `200 OK` hoặc `201 Created`.
- Payload lỗi / stale (nếu Slot 2 từ chối): trả về HTTP `400` / `422` kèm thông báo lý do; `simulator.py` sẽ in log `[FAIL 4xx]` và tiếp tục gửi các dòng tiếp theo mà không bị crash.

---

## 3. Hướng dẫn cài đặt & chạy lệnh

### 3.1. Cài đặt môi trường

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Mở file `.env` và điền thông tin thật của Arduino Cloud (`ARDUINO_CLIENT_ID`, `ARDUINO_CLIENT_SECRET`, `ARDUINO_THING_ID`). Nếu chỉ chạy Simulator + Mock Receiver thì không cần điền key Arduino.

### 3.2. Chạy Mock Receiver (Terminal 1)

```bash
python src/mock_receiver.py
```
Server lắng nghe tại `http://localhost:8000/api/gps` và có endpoint kiểm tra sống `GET http://localhost:8000/health`.

### 3.3. Chạy CSV/Excel Simulator (Terminal 2)

```bash
# 1. Chạy lộ trình bình thường (đi ra ngoài Safe Zone > 300m rồi quay về)
python src/simulator.py --file data/test_normal_route.csv --interval 1.5

# 2. Chạy kịch bản dao động sát biên 200m (test chống spam cảnh báo / hysteresis)
python src/simulator.py --file data/test_border_jitter.csv --interval 1.0

# 3. Chạy kịch bản đứng yên tại tâm Safe Zone
python src/simulator.py --file data/test_stationary.csv --interval 1.0

# 4. Chạy file dữ liệu lỗi/stale ở chế độ --raw (gửi nguyên cả lỗi cho Slot 2 bắt lỗi)
python src/simulator.py --file data/test_invalid_stale.csv --interval 1.0 --raw

# 5. Chạy file dữ liệu lỗi/stale ở chế độ --strict-filter (Slot 1 tự lọc bỏ lỗi & stale)
python src/simulator.py --file data/test_invalid_stale.csv --interval 1.0 --strict-filter

# 6. Chỉ định endpoint khác (ví dụ khi tích hợp với máy của Slot 2)
python src/simulator.py --file data/test_normal_route.csv --endpoint http://<IP_SLOT_2>:8000/api/gps
```

### 3.4. Chạy Arduino Cloud Reader

```bash
# Kiểm tra kết nối và gửi thử đúng 1 lần
python src/arduino_cloud_reader.py --once

# Chạy vòng lặp polling liên tục theo SEND_INTERVAL_SEC trong .env (mặc định 1.5s)
python src/arduino_cloud_reader.py
```

---

## 4. Mô tả 4 bộ dữ liệu kiểm thử trong `data/`

Tất cả dữ liệu được xây dựng quanh khu vực **ĐH Bách Khoa TP.HCM** với **Safe Zone mặc định:**
- **Tâm:** `lat = 10.7730`, `lon = 106.6590`
- **Bán kính:** `200m`

| File | Số dòng | Kịch bản mô phỏng | Mục đích kiểm thử (Slot 2 & Người 5) |
| :--- | :---: | :--- | :--- |
| `data/test_normal_route.csv` | 20 | Xuất phát tại tâm (0m), đi dần ra hướng Lý Thường Kiệt / Sư Vạn Hạnh tới ~375m (> 300m), rồi quay ngược lại vào tâm Safe Zone. | Kiểm tra luồng chuẩn: `IN -> OUT` (phát cảnh báo) và `OUT -> IN` (trạng thái an toàn trở lại). |
| `data/test_border_jitter.csv` | 20 | Tọa độ dao động qua lại vài mét ngay sát biên 200m (luân phiên ~195m–198m và ~202m–206m). | Kiểm tra cơ chế **chống trùng lặp cảnh báo / hysteresis / debounce** của Slot 2, tránh spam thông báo. |
| `data/test_stationary.csv` | 15 | Đứng yên tại tâm `10.7730, 106.6590` với nhiễu GPS cực nhỏ (< 2m). | Kiểm tra tính ổn định hệ thống khi thiết bị không di chuyển, không phát cảnh báo giả. |
| `data/test_invalid_stale.csv` | 12 | Gồm 2 điểm hợp lệ đối chứng, 7 điểm lỗi (`0,0`, `lat=999`, `lon=-250`, thiếu `lat`/`lon`, chuỗi `"abc"`/`"not_a_number"`), và 3 điểm có `keep_timestamp=true` cũ hơn hiện tại 15–60 phút. | Kiểm tra khả năng lọc lỗi của Slot 1 (`--strict-filter`) và khả năng bắt lỗi `invalid/stale data` của Slot 2 (`--raw`). |

---

## 5. Kịch bản quay video demo Slot 1 (khoảng 2–3 phút)

1. **Cảnh 1 – Giới thiệu cấu trúc & cấu hình (20s):**
   - Mở cây thư mục dự án (`src/`, `data/`, `.env.example`, `requirements.txt`), giới thiệu ngắn gọn luồng dữ liệu chuẩn hóa `POST /api/gps`.
2. **Cảnh 2 – Demo chạy độc lập với Mock Receiver (30s):**
   - Chia đôi màn hình terminal: bên trái chạy `python src/mock_receiver.py`, bên phải chạy `python src/simulator.py --file data/test_normal_route.csv --interval 0.8`.
   - Chỉ ra trên terminal bên trái payload JSON chuẩn hóa và dòng chẩn đoán khoảng cách chuyển từ `IN_SAFE_ZONE` -> `OUT_OF_SAFE_ZONE` (> 300m) -> `IN_SAFE_ZONE`.
3. **Cảnh 3 – Demo chống nhiễu biên & xử lý dữ liệu lỗi/stale (45s):**
   - Chạy nhanh `test_border_jitter.csv` (chỉ ra khoảng cách nhảy quanh ~196m–205m).
   - Chạy `test_invalid_stale.csv` với `--raw` (cho thấy dữ liệu lỗi & stale được gửi qua để Slot 2 bắt lỗi) và chạy lại với `--strict-filter` (cho thấy Slot 1 tự lọc bỏ toàn bộ 10 dòng lỗi/stale, chỉ gửi 2 dòng hợp lệ).
4. **Cảnh 4 – Demo đọc GPS thật từ Arduino Cloud (45s):**
   - Mở ứng dụng **Arduino IoT Remote** trên điện thoại (đang cập nhật biến `Gps` của `ABC Thing`).
   - Chạy `python src/arduino_cloud_reader.py --once` rồi chạy polling liên tục, cho thấy tọa độ thật từ điện thoại xuất hiện ngay trên Mock Receiver (hoặc Backend Slot 2) với `"source": "arduino_cloud"`.
