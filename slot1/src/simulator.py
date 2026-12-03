#!/usr/bin/env python
"""
Slot 1 – CSV/Excel GPS Simulator (chuẩn hóa theo LocationFix của Slot 2).

Đọc dữ liệu GPS từ file .csv hoặc .xlsx, tự động cập nhật timestamp sang thời gian thực
(hoặc giữ nguyên khi keep_timestamp=true để test stale data), chuẩn hóa về schema LocationFix
(fix_id, device_id, latitude, longitude, timestamp, accuracy_m, battery, sos)
và gửi HTTP POST tới TARGET_ENDPOINT.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path
from typing import Any

import pandas as pd
import requests
from dotenv import load_dotenv

try:
    from src.gps_common import (
        DEFAULT_DEVICE_ID,
        DEFAULT_ENDPOINT_TEMPLATE,
        DEFAULT_STALE_THRESHOLD_SEC,
        build_location_fix_payload,
        generate_fix_id,
        is_stale_timestamp,
        now_iso_vn,
        parse_float,
        parse_optional_bool,
        resolve_endpoint,
        validate_coordinates,
    )
except ImportError:
    from gps_common import (
        DEFAULT_DEVICE_ID,
        DEFAULT_ENDPOINT_TEMPLATE,
        DEFAULT_STALE_THRESHOLD_SEC,
        build_location_fix_payload,
        generate_fix_id,
        is_stale_timestamp,
        now_iso_vn,
        parse_float,
        parse_optional_bool,
        resolve_endpoint,
        validate_coordinates,
    )

DEFAULT_TIMEOUT_SEC = 10.0


def is_truthy(value: Any) -> bool:
    """Chuyển đổi giá trị cột keep_timestamp sang bool."""
    parsed = parse_optional_bool(value)
    return bool(parsed) if parsed is not None else False


def clean_cell(value: Any) -> Any:
    """Chuyển NaN của pandas về None để serialize JSON an toàn."""
    if value is None:
        return None
    if isinstance(value, float) and pd.isna(value):
        return None
    if pd.isna(value):
        return None
    if isinstance(value, str):
        stripped = value.strip()
        return stripped if stripped != "" else None
    return value


def load_dataset(file_path: Path) -> pd.DataFrame:
    """Đọc dữ liệu từ file .csv hoặc .xlsx (hỗ trợ cả cột latitude/longitude và lat/lon)."""
    if not file_path.exists():
        raise FileNotFoundError(f"Không tìm thấy file dữ liệu: {file_path}")

    suffix = file_path.suffix.lower()
    if suffix == ".csv":
        df = pd.read_csv(file_path, dtype=object, keep_default_na=True)
    elif suffix in {".xlsx", ".xls"}:
        df = pd.read_excel(file_path, dtype=object, engine="openpyxl")
    else:
        raise ValueError(
            f"Định dạng file không được hỗ trợ ({suffix}). Chỉ hỗ trợ .csv và .xlsx."
        )

    df.columns = [str(col).strip().lower() for col in df.columns]
    has_lat = "latitude" in df.columns or "lat" in df.columns
    has_lon = "longitude" in df.columns or "lon" in df.columns
    if not (has_lat and has_lon):
        raise ValueError(
            f"File thiếu cột bắt buộc 'latitude'/'lat' hoặc 'longitude'/'lon'. "
            f"Các cột hiện có: {list(df.columns)}"
        )
    return df


def resolve_timestamp(row: dict[str, Any]) -> str:
    """
    Lấy timestamp cho bản ghi:
    - Nếu keep_timestamp=true và cột timestamp có giá trị -> giữ nguyên để test stale data.
    - Ngược lại -> cập nhật sang thời gian thực hiện tại (+07:00, millisecond).
    """
    keep_ts = is_truthy(row.get("keep_timestamp"))
    raw_ts = clean_cell(row.get("timestamp"))
    if keep_ts and raw_ts is not None:
        return str(raw_ts)
    return now_iso_vn()


def resolve_raw_number(value: Any) -> Any:
    """
    Trong chế độ --raw: chuyển sang float nếu parse được số hợp lệ,
    nếu không giữ nguyên giá trị lỗi (None hoặc chuỗi gốc) để Slot 2 test bắt lỗi.
    """
    cleaned = clean_cell(value)
    if cleaned is None:
        return None
    parsed = parse_float(cleaned)
    return parsed if parsed is not None else cleaned


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Slot 1 – Giả lập gửi LocationFix từ CSV/Excel tới Slot 2/4."
    )
    parser.add_argument(
        "--file",
        required=True,
        type=str,
        help="Đường dẫn tới file dữ liệu .csv hoặc .xlsx.",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=None,
        help="Thời gian nghỉ giữa các dòng (giây). Mặc định 1.5s hoặc SEND_INTERVAL_SEC trong .env.",
    )
    parser.add_argument(
        "--endpoint",
        type=str,
        default=None,
        help="URL endpoint đích (hỗ trợ {device_id}). Mặc định lấy từ TARGET_ENDPOINT trong .env.",
    )
    parser.add_argument(
        "--device-id",
        type=str,
        default=None,
        help="Ghi đè device_id (mặc định D001 khớp seed_data.py của Slot 2).",
    )
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--strict-filter",
        action="store_true",
        help="Lọc bỏ các dòng tọa độ lỗi hoặc timestamp cũ (stale) trước khi gửi.",
    )
    mode_group.add_argument(
        "--raw",
        action="store_true",
        help="Gửi nguyên cả các dòng lỗi/stale (không lọc) để Slot 2 / Người 5 test bắt lỗi.",
    )
    parser.add_argument(
        "--stale-threshold",
        type=float,
        default=DEFAULT_STALE_THRESHOLD_SEC,
        help="Ngưỡng thời gian (giây) coi là stale khi dùng --strict-filter (mặc định 60s khớp Slot 2).",
    )
    return parser.parse_args()


def main() -> int:
    load_dotenv()
    args = parse_args()

    endpoint_template = (
        args.endpoint
        or os.getenv("TARGET_ENDPOINT", DEFAULT_ENDPOINT_TEMPLATE).strip()
    )
    default_device_id = (
        args.device_id
        or os.getenv("DEVICE_ID", DEFAULT_DEVICE_ID).strip()
        or DEFAULT_DEVICE_ID
    )

    try:
        interval = (
            args.interval
            if args.interval is not None
            else float(os.getenv("SEND_INTERVAL_SEC", "1.5"))
        )
        if interval < 0:
            raise ValueError("interval phải >= 0")
    except ValueError as exc:
        print(f"[ERROR] Giá trị interval không hợp lệ: {exc}")
        return 1

    try:
        df = load_dataset(Path(args.file))
    except Exception as exc:
        print(f"[ERROR] Không thể đọc file dữ liệu: {exc}")
        return 1

    if args.raw:
        mode_name = "RAW (gửi nguyên cả dòng lỗi/stale)"
    elif args.strict_filter:
        mode_name = f"STRICT-FILTER (lọc bỏ tọa độ lỗi & stale > {args.stale_threshold:.0f}s)"
    else:
        mode_name = "STANDARD (lọc bỏ tọa độ lỗi, vẫn gửi stale nếu keep_timestamp=true)"

    total_rows = len(df)
    print("=== Slot 1: CSV/Excel GPS Simulator (S2 LocationFix) ===")
    print(f"File          : {args.file} ({total_rows} dòng)")
    print(f"Target URL    : {endpoint_template}")
    print(f"Interval      : {interval}s/dòng")
    print(f"Mode          : {mode_name}")
    print("========================================================")

    sent_ok = 0
    sent_fail = 0
    skipped = 0

    session = requests.Session()

    try:
        for idx, (_, series) in enumerate(df.iterrows(), start=1):
            row = series.to_dict()
            row_device_id = str(clean_cell(row.get("device_id")) or default_device_id)
            if args.device_id:
                row_device_id = args.device_id

            fix_id = str(clean_cell(row.get("fix_id")) or generate_fix_id(f"SIM{idx:03d}"))
            raw_lat = clean_cell(row.get("latitude") if "latitude" in row else row.get("lat"))
            raw_lon = clean_cell(row.get("longitude") if "longitude" in row else row.get("lon"))
            timestamp = resolve_timestamp(row)
            accuracy_m = parse_float(clean_cell(row.get("accuracy_m")))
            battery = parse_float(clean_cell(row.get("battery")))
            sos = parse_optional_bool(clean_cell(row.get("sos")))
            note = clean_cell(row.get("note"))
            note_suffix = f" | note={note}" if note else ""

            if args.raw:
                payload = build_location_fix_payload(
                    fix_id=fix_id,
                    device_id=row_device_id,
                    latitude=resolve_raw_number(raw_lat),
                    longitude=resolve_raw_number(raw_lon),
                    timestamp=timestamp,
                    accuracy_m=accuracy_m,
                    battery=battery,
                    sos=sos,
                )
            else:
                is_valid, lat_f, lon_f, reason = validate_coordinates(raw_lat, raw_lon)
                if not is_valid:
                    skipped += 1
                    print(
                        f"[{idx:02d}/{total_rows:02d}] [SKIP] Tọa độ lỗi: {reason}"
                        f"{note_suffix}"
                    )
                    if idx < total_rows and interval > 0:
                        time.sleep(interval)
                    continue

                if args.strict_filter:
                    stale, stale_reason = is_stale_timestamp(
                        timestamp, max_age_sec=args.stale_threshold
                    )
                    if stale:
                        skipped += 1
                        print(
                            f"[{idx:02d}/{total_rows:02d}] [SKIP] {stale_reason}"
                            f"{note_suffix}"
                        )
                        if idx < total_rows and interval > 0:
                            time.sleep(interval)
                        continue

                payload = build_location_fix_payload(
                    fix_id=fix_id,
                    device_id=row_device_id,
                    latitude=lat_f,
                    longitude=lon_f,
                    timestamp=timestamp,
                    accuracy_m=accuracy_m,
                    battery=battery,
                    sos=sos,
                )

            endpoint = resolve_endpoint(endpoint_template, row_device_id)
            try:
                resp = session.post(
                    endpoint,
                    json=payload,
                    headers={"Content-Type": "application/json"},
                    timeout=DEFAULT_TIMEOUT_SEC,
                )
                if 200 <= resp.status_code < 300:
                    sent_ok += 1
                    print(
                        f"[{idx:02d}/{total_rows:02d}] [OK {resp.status_code}] "
                        f"fix={payload['fix_id']} dev={payload['device_id']} "
                        f"lat={payload['latitude']} lon={payload['longitude']} "
                        f"acc={payload['accuracy_m']} ts={payload['timestamp']}{note_suffix}"
                    )
                else:
                    sent_fail += 1
                    print(
                        f"[{idx:02d}/{total_rows:02d}] [FAIL {resp.status_code}] "
                        f"fix={payload['fix_id']} lat={payload['latitude']} "
                        f"lon={payload['longitude']} resp={resp.text[:160]!r}{note_suffix}"
                    )
            except requests.RequestException as exc:
                sent_fail += 1
                print(
                    f"[{idx:02d}/{total_rows:02d}] [ERROR] Không thể POST tới {endpoint}: "
                    f"{exc}{note_suffix}"
                )

            if idx < total_rows and interval > 0:
                time.sleep(interval)

    except KeyboardInterrupt:
        print("\n[INFO] Đã dừng simulator theo yêu cầu người dùng.")

    print("--------------------------------------------------------")
    print(
        f"Hoàn tất: Tổng={total_rows} | Thành công={sent_ok} | "
        f"Thất bại={sent_fail} | Đã lọc bỏ={skipped}"
    )
    return 0 if sent_fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
