from datetime import datetime

from app.alerts.acknowledgments import Acknowledgment
from app.schemas.alert import AlertEvent


class AlertRead(AlertEvent):
    acknowledged: bool = False
    acknowledged_at: datetime | None = None
    acknowledged_by: str | None = None

    @classmethod
    def from_event(cls, event: AlertEvent, acknowledgment: Acknowledgment | None) -> "AlertRead":
        return cls(
            **event.model_dump(),
            acknowledged=acknowledgment is not None,
            acknowledged_at=acknowledgment.acknowledged_at if acknowledgment else None,
            acknowledged_by=acknowledgment.guardian_id if acknowledgment else None,
        )
