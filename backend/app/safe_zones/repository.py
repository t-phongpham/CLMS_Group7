"""Queries for circular zones persisted in SQLite."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.safe_zone import SafeZone


def get_safe_zone(session: Session, zone_id: str) -> SafeZone | None:
    return session.get(SafeZone, zone_id)


def list_safe_zones(
    session: Session, device_id: str, *, active_only: bool = False
) -> list[SafeZone]:
    query = select(SafeZone).where(SafeZone.device_id == device_id).order_by(SafeZone.id)
    if active_only:
        query = query.where(SafeZone.is_active.is_(True))
    return list(session.scalars(query))
