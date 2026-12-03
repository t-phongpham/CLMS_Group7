"""Các hàm dùng chung cho Slot 1: chuẩn hóa LocationFix khớp 100% contract Slot 2."""

from __future__ import annotations

import math
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional, Tuple

VN_TZ = timezone(timedelta(hours=7))

# Tâm Safe Zone kiểm thử: ĐH Bách Khoa TP.HCM (bán kính 200m)
DEFAULT_SAFE_ZONE_LAT = 10.7730
DEFAULT_SAFE_ZONE_LON = 106.6590
DEFAULT_SAFE_ZONE_RADIUS_M = 200.0

# Khớp với cấu hình mặc định của Slot 2 (backend/app/core/config.py)
DEFAULT_STALE_THRESHOLD_SEC = 60.0
DEFAULT_MAX_ACCURACY_M = 50.0
DEFAULT_ENDPOINT_TEMPLATE = "http://localhost:8000/api/v1/devices/{device_id}/locations"
DEFAULT_DEVICE_ID = "D001"


def now_iso_vn() -> str:
    """
    Trả về thời gian hiện tại theo chuẩn ISO-8601 múi giờ +07:00 với độ chính xác millisecond.
    Đảm bảo timestamp luôn tăng nghiêm ngặt (strictly increasing) theo yêu cầu của Slot 2.
    """
    return datetime.now(VN_TZ).isoformat(timespec="milliseconds")


def generate_fix_id(prefix: str = "S1") -> str:
    """Tạo fix_id duy nhất, ổn định cho mỗi lần đo."""
    return f"{prefix}-{uuid.uuid4().hex[:10].upper()}"


def resolve_endpoint(template: str, device_id: str) -> str:
    """Thay thế placeholder {device_id} trong URL đích nếu có."""
    if "{device_id}" in template:
        return template.format(device_id=device_id)
    return template


def parse_float(value: Any) -> Optional[float]:
    """Chuyển đổi giá trị sang float an toàn; trả về None nếu không hợp lệ hoặc rỗng/NaN."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        num = float(value)
        return None if (math.isnan(num) or math.isinf(num)) else num
    if isinstance(value, str):
        text = value.strip()
        if not text or text.lower() in {"nan", "none", "null", "na", "n/a"}:
            return None
        try:
            num = float(text)
        except ValueError:
            return None
        return None if (math.isnan(num) or math.isinf(num)) else num
    return None


def parse_optional_bool(value: Any) -> Optional[bool]:
    """Chuyển đổi giá trị sang bool tùy chọn (hỗ trợ true/false/1/0/yes/no)."""
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        if isinstance(value, float) and math.isnan(value):
            return None
        return bool(int(value))
    text = str(value).strip().lower()
    if not text or text in {"nan", "none", "null", "na", "n/a"}:
        return None
    if text in {"true", "1", "yes", "y"}:
        return True
    if text in {"false", "0", "no", "n"}:
        return False
    return None


def validate_coordinates(lat: Any, lon: Any) -> Tuple[bool, Optional[float], Optional[float], str]:
    """
    Kiểm tra tính hợp lệ của cặp tọa độ (latitude, longitude).
    Trả về tuple: (is_valid, parsed_lat, parsed_lon, reason).
    """
    lat_f = parse_float(lat)
    lon_f = parse_float(lon)

    if lat_f is None:
        return False, None, lon_f, f"latitude không hợp lệ hoặc rỗng ({lat!r})"
    if lon_f is None:
        return False, lat_f, None, f"longitude không hợp lệ hoặc rỗng ({lon!r})"
    if lat_f == 0.0 and lon_f == 0.0:
        return False, lat_f, lon_f, "tọa độ (0, 0) không hợp lệ (GPS chưa fix)"
    if not (-90.0 <= lat_f <= 90.0):
        return False, lat_f, lon_f, f"latitude ngoài khoảng [-90, 90] ({lat_f})"
    if not (-180.0 <= lon_f <= 180.0):
        return False, lat_f, lon_f, f"longitude ngoài khoảng [-180, 180] ({lon_f})"

    return True, lat_f, lon_f, "ok"


def parse_iso_timestamp(ts_value: Any) -> Optional[datetime]:
    """Parse chuỗi ISO-8601 thành datetime (có timezone)."""
    if ts_value is None:
        return None
    text = str(ts_value).strip()
    if not text or text.lower() in {"nan", "none", "null"}:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=VN_TZ)
    return dt


def is_stale_timestamp(
    ts_value: Any,
    max_age_sec: float = DEFAULT_STALE_THRESHOLD_SEC,
) -> Tuple[bool, str]:
    """Kiểm tra timestamp có bị cũ quá ngưỡng cho phép (mặc định 60s khớp Slot 2) hay không."""
    dt = parse_iso_timestamp(ts_value)
    if dt is None:
        return True, f"timestamp không đúng chuẩn ISO-8601 ({ts_value!r})"
    now = datetime.now(VN_TZ)
    age_sec = (now - dt.astimezone(VN_TZ)).total_seconds()
    if age_sec > max_age_sec:
        return True, f"dữ liệu cũ (stale) hơn {age_sec:.0f}s (ngưỡng {max_age_sec:.0f}s)"
    return False, "ok"


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Tính khoảng cách đường chim bay (mét) giữa 2 tọa độ GPS theo công thức Haversine."""
    earth_radius_m = 6371000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)

    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    return 2.0 * earth_radius_m * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def build_location_fix_payload(
    device_id: str,
    latitude: Any,
    longitude: Any,
    timestamp: Optional[str] = None,
    fix_id: Optional[str] = None,
    accuracy_m: Any = None,
    battery: Any = None,
    sos: Any = None,
) -> dict[str, Any]:
    """
    Tạo payload JSON chuẩn hóa LocationFix khớp 100% với backend/app/schemas/location.py
    của Slot 2 (extra='forbid' -> chỉ chứa đúng 8 trường hợp lệ).
    """
    return {
        "fix_id": fix_id if fix_id else generate_fix_id(),
        "device_id": device_id,
        "latitude": latitude,
        "longitude": longitude,
        "timestamp": timestamp if timestamp else now_iso_vn(),
        "accuracy_m": accuracy_m,
        "battery": battery,
        "sos": sos,
    }
