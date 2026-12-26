from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import Any, Optional, Tuple

import requests
from dotenv import load_dotenv

try:
    from src.gps_common import (
        DEFAULT_DEVICE_ID,
        DEFAULT_ENDPOINT_TEMPLATE,
        build_location_fix_payload,
        build_request_headers,
        describe_auth,
        generate_fix_id,
        now_iso_vn,
        parse_float,
        resolve_endpoint,
        summarize_backend_response,
        validate_coordinates,
    )
except ImportError:
    from gps_common import (
        DEFAULT_DEVICE_ID,
        DEFAULT_ENDPOINT_TEMPLATE,
        build_location_fix_payload,
        build_request_headers,
        describe_auth,
        generate_fix_id,
        now_iso_vn,
        parse_float,
        resolve_endpoint,
        summarize_backend_response,
        validate_coordinates,
    )

ARDUINO_TOKEN_URL = "https://api2.arduino.cc/iot/v1/clients/token"
ARDUINO_API_BASE = "https://api2.arduino.cc/iot/v2"
ARDUINO_AUDIENCE = "https://api2.arduino.cc/iot"
DEFAULT_TIMEOUT_SEC = 10.0


class ArduinoCloudClient:
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        thing_id: str,
        variable_name: str = "Gps",
        timeout: float = DEFAULT_TIMEOUT_SEC,
    ) -> None:
        self.client_id = client_id
        self.client_secret = client_secret
        self.thing_id = thing_id
        self.variable_name = variable_name
        self.timeout = timeout

        self._session = requests.Session()
        self._access_token: Optional[str] = None
        self._token_expires_at: float = 0.0

    def authenticate(self, force: bool = False) -> str:
        now = time.time()
        if not force and self._access_token and now < (self._token_expires_at - 30.0):
            return self._access_token

        payload = {
            "grant_type": "client_credentials",
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "audience": ARDUINO_AUDIENCE,
        }
        headers = {"Content-Type": "application/x-www-form-urlencoded"}

        response = self._session.post(
            ARDUINO_TOKEN_URL,
            data=payload,
            headers=headers,
            timeout=self.timeout,
        )
        response.raise_for_status()
        data = response.json()

        access_token = data.get("access_token")
        if not access_token:
            raise RuntimeError(f"Phản hồi OAuth2 không chứa access_token: {data}")

        expires_in = float(data.get("expires_in", 300))
        self._access_token = access_token
        self._token_expires_at = now + expires_in
        return self._access_token

    def fetch_gps_raw_value(self) -> Any:
        token = self.authenticate()
        url = f"{ARDUINO_API_BASE}/things/{self.thing_id}/properties"
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        }

        response = self._session.get(url, headers=headers, timeout=self.timeout)
        if response.status_code == 401:
            token = self.authenticate(force=True)
            headers["Authorization"] = f"Bearer {token}"
            response = self._session.get(url, headers=headers, timeout=self.timeout)

        response.raise_for_status()
        properties = response.json()
        if not isinstance(properties, list):
            raise RuntimeError(f"Dữ liệu properties trả về không hợp lệ: {properties!r}")

        target_lower = self.variable_name.strip().lower()
        for prop in properties:
            if not isinstance(prop, dict):
                continue
            name = str(prop.get("name", "")).strip()
            var_name = str(prop.get("variable_name", "")).strip()
            if (
                name == self.variable_name
                or var_name == self.variable_name
                or name.lower() == target_lower
                or var_name.lower() == target_lower
            ):
                return prop.get("last_value")

        available = [
            f"{p.get('name')} ({p.get('variable_name')})"
            for p in properties
            if isinstance(p, dict)
        ]
        raise KeyError(
            f"Không tìm thấy biến '{self.variable_name}' trong Thing '{self.thing_id}'. "
            f"Các biến hiện có: {available}"
        )


def parse_arduino_gps_value(raw_value: Any) -> Tuple[Any, Any]:
    if raw_value is None:
        raise ValueError("Giá trị biến Gps đang rỗng (None).")

    data: Any = raw_value
    if isinstance(raw_value, str):
        text = raw_value.strip()
        if not text:
            raise ValueError("Giá trị biến Gps là chuỗi rỗng.")
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Không thể parse JSON từ biến Gps: {raw_value!r}") from exc

    if not isinstance(data, dict):
        raise ValueError(f"Định dạng biến Gps không phải JSON object: {data!r}")

    lat = data.get("lat") if "lat" in data else data.get("latitude")
    lon = data.get("lon") if "lon" in data else data.get("longitude")
    return lat, lon


def send_payload(
    endpoint: str,
    payload: dict[str, Any],
    headers: Optional[dict[str, str]] = None,
    timeout: float = DEFAULT_TIMEOUT_SEC,
) -> requests.Response:
    return requests.post(
        endpoint,
        json=payload,
        headers=headers or build_request_headers(),
        timeout=timeout,
    )


def parse_default_accuracy(raw_value: Optional[str]) -> Optional[float]:
    if raw_value is None:
        return None
    text = raw_value.strip()
    if not text:
        return None
    parsed = parse_float(text)
    if parsed is None or parsed < 0:
        raise ValueError(f"accuracy phải là số không âm (nhận {raw_value!r})")
    return parsed


def run_once(
    client: ArduinoCloudClient,
    endpoint_template: str,
    device_id: str,
    headers: Optional[dict[str, str]] = None,
    default_accuracy_m: Optional[float] = None,
) -> bool:
    try:
        raw_value = client.fetch_gps_raw_value()
    except requests.RequestException as exc:
        print(f"[ERROR] Lỗi kết nối Arduino Cloud: {exc}")
        return False
    except Exception as exc:
        print(f"[ERROR] Lỗi đọc biến '{client.variable_name}': {exc}")
        return False

    try:
        raw_lat, raw_lon = parse_arduino_gps_value(raw_value)
    except ValueError as exc:
        print(f"[WARN] Bỏ qua dữ liệu không hợp lệ từ Arduino Cloud: {exc}")
        return False

    is_valid, lat_f, lon_f, reason = validate_coordinates(raw_lat, raw_lon)
    if not is_valid:
        print(f"[WARN] Tọa độ không hợp lệ ({reason}) | raw={raw_value!r} -> bỏ qua.")
        return False

    payload = build_location_fix_payload(
        fix_id=generate_fix_id("ARD"),
        device_id=device_id,
        latitude=lat_f,
        longitude=lon_f,
        timestamp=now_iso_vn(),
        accuracy_m=default_accuracy_m,
        battery=None,
        sos=None,
    )
    endpoint = resolve_endpoint(endpoint_template, device_id)

    try:
        resp = send_payload(endpoint, payload, headers)
        backend_summary = summarize_backend_response(resp)
        if 200 <= resp.status_code < 300:
            print(
                f"[OK {resp.status_code}] POST {endpoint} | fix_id={payload['fix_id']} "
                f"lat={lat_f:.6f}, lon={lon_f:.6f}, acc={payload['accuracy_m']}, "
                f"ts={payload['timestamp']}{backend_summary}"
            )
            return True
        print(
            f"[FAIL {resp.status_code}] POST {endpoint} |"
            f"{backend_summary or ' body=' + repr(resp.text[:200])}"
        )
        return False
    except requests.RequestException as exc:
        print(f"[ERROR] Không thể gửi tới {endpoint}: {exc}")
        return False


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Slot 1 – Đọc tọa độ GPS từ Arduino Cloud và đẩy LocationFix tới Slot 2/4."
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Chỉ đọc và gửi 1 lần rồi thoát (dùng để kiểm tra kết nối).",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=None,
        help="Chu kỳ polling (giây). Mặc định lấy từ SEND_INTERVAL_SEC trong .env (1.5s).",
    )
    parser.add_argument(
        "--endpoint",
        type=str,
        default=None,
        help="Endpoint đích HTTP POST (hỗ trợ {device_id}). Mặc định lấy từ TARGET_ENDPOINT.",
    )
    parser.add_argument(
        "--device-id",
        type=str,
        default=None,
        help="Mã thiết bị đã đăng ký trong Slot 2 (mặc định D001 hoặc DEVICE_ID trong .env).",
    )
    parser.add_argument(
        "--device-key",
        type=str,
        default=None,
        help="Khóa thiết bị gửi qua header X-Device-Key. Mặc định lấy từ DEVICE_KEY trong .env.",
    )
    parser.add_argument(
        "--ingest-secret",
        type=str,
        default=None,
        help="Secret dùng chung gửi qua header X-Device-Secret khi không có device key.",
    )
    parser.add_argument(
        "--default-accuracy",
        type=str,
        default=None,
        help="Độ chính xác GPS mặc định (mét) khi Arduino không báo accuracy_m. Mặc định lấy từ ARDUINO_DEFAULT_ACCURACY_M trong .env (rỗng = None).",
    )
    return parser.parse_args()


def main() -> int:
    load_dotenv()
    args = parse_args()

    client_id = os.getenv("ARDUINO_CLIENT_ID", "").strip()
    client_secret = os.getenv("ARDUINO_CLIENT_SECRET", "").strip()
    thing_id = os.getenv("ARDUINO_THING_ID", "").strip()
    variable_name = os.getenv("ARDUINO_VARIABLE_NAME", "Gps").strip() or "Gps"
    endpoint_template = (
        args.endpoint
        or os.getenv("TARGET_ENDPOINT", DEFAULT_ENDPOINT_TEMPLATE).strip()
    )
    device_id = (
        args.device_id
        or os.getenv("DEVICE_ID", DEFAULT_DEVICE_ID).strip()
        or DEFAULT_DEVICE_ID
    )

    device_key = args.device_key or os.getenv("DEVICE_KEY", "").strip() or None
    ingest_secret = args.ingest_secret or os.getenv("DEVICE_INGEST_SECRET", "").strip() or None
    headers = build_request_headers(device_key, ingest_secret)

    try:
        interval = (
            args.interval
            if args.interval is not None
            else float(os.getenv("SEND_INTERVAL_SEC", "1.5"))
        )
        if interval <= 0:
            raise ValueError("interval phải > 0")
    except ValueError as exc:
        print(f"[ERROR] Giá trị SEND_INTERVAL_SEC/--interval không hợp lệ: {exc}")
        return 1

    raw_default_accuracy = (
        args.default_accuracy
        if args.default_accuracy is not None
        else os.getenv("ARDUINO_DEFAULT_ACCURACY_M", "")
    )
    try:
        default_accuracy_m = parse_default_accuracy(raw_default_accuracy)
    except ValueError as exc:
        print(f"[ERROR] Giá trị ARDUINO_DEFAULT_ACCURACY_M/--default-accuracy không hợp lệ: {exc}")
        return 1

    missing = [
        name
        for name, val in [
            ("ARDUINO_CLIENT_ID", client_id),
            ("ARDUINO_CLIENT_SECRET", client_secret),
            ("ARDUINO_THING_ID", thing_id),
        ]
        if not val or val.startswith("your_")
    ]
    if missing:
        print(
            "[ERROR] Thiếu cấu hình Arduino Cloud trong file .env: "
            + ", ".join(missing)
        )
        print("Hãy sao chép .env.example thành .env và điền thông tin xác thực thật.")
        return 1

    client = ArduinoCloudClient(
        client_id=client_id,
        client_secret=client_secret,
        thing_id=thing_id,
        variable_name=variable_name,
    )

    resolved_url = resolve_endpoint(endpoint_template, device_id)
    print("=== Slot 1: Arduino Cloud GPS Reader (S2 LocationFix) ===")
    print(f"Thing ID      : {thing_id}")
    print(f"Variable      : {variable_name}")
    print(f"Device ID     : {device_id}")
    print(f"Target URL    : {resolved_url}")
    print(f"Auth header   : {describe_auth(device_key, ingest_secret)}")
    print(f"Default acc   : {f'{default_accuracy_m}m' if default_accuracy_m is not None else 'None'}")
    print(f"Mode          : {'--once (1 lần)' if args.once else f'Polling mỗi {interval}s'}")
    print("=========================================================")

    if args.once:
        ok = run_once(client, endpoint_template, device_id, headers, default_accuracy_m)
        return 0 if ok else 1

    try:
        while True:
            cycle_start = time.monotonic()
            run_once(client, endpoint_template, device_id, headers, default_accuracy_m)
            elapsed = time.monotonic() - cycle_start
            sleep_time = max(0.0, interval - elapsed)
            if sleep_time > 0:
                time.sleep(sleep_time)
    except KeyboardInterrupt:
        print("\n[INFO] Đã dừng Arduino Cloud GPS Reader theo yêu cầu người dùng.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
