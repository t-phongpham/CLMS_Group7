"""Router registration point for the modular backend."""

from fastapi import APIRouter

from app.api.routes import alerts, auth, devices, safe_zones

router = APIRouter()


@router.get("/health", tags=["system"])
def health() -> dict[str, str]:
    """Report process liveness."""
    return {"status": "ok"}


router.include_router(auth.router)
router.include_router(devices.router)
router.include_router(safe_zones.router)
router.include_router(alerts.router)
