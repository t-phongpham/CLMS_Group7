"""Router registration point for the modular backend."""

from fastapi import APIRouter

router = APIRouter()


@router.get("/health", tags=["system"])
def health() -> dict[str, str]:
    """Report process liveness."""
    return {"status": "ok"}
