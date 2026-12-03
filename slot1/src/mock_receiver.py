#!/usr/bin/env python
"""
Slot 1 – Mock HTTP Receiver (giả lập endpoint ingestion S2/S4 để test độc lập).

Mở route chính POST /api/v1/devices/{device_id}/locations (và alias POST /api/gps),
in đẹp payload LocationFix nhận được kèm chẩn đoán nhanh (hợp lệ/lỗi/stale/khoảng cách
tới tâm Safe Zone ĐH Bách Khoa TP.HCM) và trả về 200 OK.
"""

from __future__ import annotations

import argparse
import json
from typing import Any, Optional

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

try:
    from src.gps_common import (
        DEFAULT_SAFE_ZONE_LAT,
        DEFAULT_SAFE_ZONE_LON,
        DEFAULT_SAFE_ZONE_RADIUS_M,
        haversine_meters,
        is_stale_timestamp,
        now_iso_vn,
        validate_coordinates,
    )
except ImportError:
    from gps_common import (
        DEFAULT_SAFE_ZONE_LAT,
        DEFAULT_SAFE_ZONE_LON,
        DEFAULT_SAFE_ZONE_RADIUS_M,
        haversine_meters,
        is_stale_timestamp,
        now_iso_vn,
        validate_coordinates,
    )

ALLOWED_LOCATION_FIX_KEYS = {
    "fix_id",
    "device_id",
    "latitude",
    "longitude",
    "timestamp",
    "accuracy_m",
    "battery",
    "sos",
}

app = FastAPI(title="Slot 1 Mock GPS Receiver (S2/S4 Contract)", version="2.0.0")
_received_count = 0


@app.get("/health")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "received_count": _received_count,
        "server_time": now_iso_vn(),
    }


async def _handle_location_post(request: Request, route_label: str, path_device_id: Optional[str] = None) -> JSONResponse:
    global _received_count
    _received_count += 1

    try:
        payload = await request.json()
    except Exception as exc:
        print(f"\n[#{_received_count}] [INVALID JSON] {exc}")
        return JSONResponse(
            status_code=400,
            content={"status": "error", "message": "Invalid JSON body"},
        )

    is_dict = isinstance(payload, dict)
    raw_lat = payload.get("latitude", payload.get("lat")) if is_dict else None
    raw_lon = payload.get("longitude", payload.get("lon")) if is_dict else None

    is_valid, lat_f, lon_f, coord_reason = validate_coordinates(raw_lat, raw_lon)
    stale, stale_reason = is_stale_timestamp(
        payload.get("timestamp") if is_dict else None
    )

    diagnostics: list[str] = []
    if is_dict:
        extra_keys = set(payload.keys()) - ALLOWED_LOCATION_FIX_KEYS
        if extra_keys:
            diagnostics.append(f"schema=EXTRA_KEYS({sorted(extra_keys)})")
        else:
            diagnostics.append("schema=S2_OK")
        if path_device_id and payload.get("device_id") != path_device_id:
            diagnostics.append(f"device_mismatch(path={path_device_id}, body={payload.get('device_id')})")

    if is_valid and lat_f is not None and lon_f is not None:
        dist_m = haversine_meters(
            DEFAULT_SAFE_ZONE_LAT, DEFAULT_SAFE_ZONE_LON, lat_f, lon_f
        )
        zone_status = (
            "IN_SAFE_ZONE" if dist_m <= DEFAULT_SAFE_ZONE_RADIUS_M else "OUT_OF_SAFE_ZONE"
        )
        diagnostics.append(f"coords=VALID ({dist_m:.1f}m | {zone_status})")
    else:
        diagnostics.append(f"coords=INVALID ({coord_reason})")

    diagnostics.append(f"timestamp=STALE ({stale_reason})" if stale else "timestamp=FRESH")

    print(f"\n================ [#{_received_count}] POST {route_label} ({now_iso_vn()}) ================")
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    print(f"-> Chẩn đoán nhanh: {' | '.join(diagnostics)}")
    print("=" * 72)

    return JSONResponse(
        status_code=200,
        content={
            "status": "ok",
            "received_id": _received_count,
            "received_at": now_iso_vn(),
            "diagnostics": diagnostics,
        },
    )


@app.post("/api/v1/devices/{device_id}/locations")
async def receive_device_location(device_id: str, request: Request) -> JSONResponse:
    return await _handle_location_post(
        request,
        route_label=f"/api/v1/devices/{device_id}/locations",
        path_device_id=device_id,
    )


@app.post("/api/gps")
async def receive_gps_legacy(request: Request) -> JSONResponse:
    return await _handle_location_post(request, route_label="/api/gps")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Slot 1 – Mock HTTP Receiver chạy ở port 8000 để test ingestion S2/S4."
    )
    parser.add_argument("--host", default="0.0.0.0", help="Host bind (mặc định 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8000, help="Port lắng nghe (mặc định 8000)")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    print(f"Khởi chạy Mock Receiver tại http://{args.host}:{args.port}/api/v1/devices/{{device_id}}/locations")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
