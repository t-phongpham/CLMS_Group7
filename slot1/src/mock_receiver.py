#!/usr/bin/env python
"""
Slot 1 – Mock HTTP Receiver (thay thế tạm Backend Slot 2 để test độc lập).

Chạy server FastAPI tại port 8000, mở route POST /api/gps, in đẹp payload JSON nhận được
kèm chẩn đoán nhanh (hợp lệ/lỗi/stale/khoảng cách tới tâm Safe Zone ĐH Bách Khoa TP.HCM)
và trả về 200 OK.
"""

from __future__ import annotations

import argparse
import json
from typing import Any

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

app = FastAPI(title="Slot 1 Mock GPS Receiver", version="1.0.0")
_received_count = 0


@app.get("/health")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "received_count": _received_count,
        "server_time": now_iso_vn(),
    }


@app.post("/api/gps")
async def receive_gps(request: Request) -> JSONResponse:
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

    is_valid, lat_f, lon_f, coord_reason = validate_coordinates(
        payload.get("lat") if isinstance(payload, dict) else None,
        payload.get("lon") if isinstance(payload, dict) else None,
    )
    stale, stale_reason = is_stale_timestamp(
        payload.get("timestamp") if isinstance(payload, dict) else None
    )

    diagnostics: list[str] = []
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

    if stale:
        diagnostics.append(f"timestamp=STALE ({stale_reason})")
    else:
        diagnostics.append("timestamp=FRESH")

    print(f"\n================ [#{_received_count}] POST /api/gps ({now_iso_vn()}) ================")
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    print(f"-> Chẩn đoán nhanh: {' | '.join(diagnostics)}")
    print("=" * 68)

    return JSONResponse(
        status_code=200,
        content={
            "status": "ok",
            "received_id": _received_count,
            "received_at": now_iso_vn(),
            "diagnostics": diagnostics,
        },
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Slot 1 – Mock HTTP Receiver chạy ở port 8000 để test POST /api/gps."
    )
    parser.add_argument("--host", default="0.0.0.0", help="Host bind (mặc định 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8000, help="Port lắng nghe (mặc định 8000)")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    print(f"Khởi chạy Mock Receiver tại http://{args.host}:{args.port}/api/gps")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
