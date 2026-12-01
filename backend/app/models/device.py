"""Device records shared with future API and safety modules."""

from enum import StrEnum
from uuid import uuid4

from sqlalchemy import Enum, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class DeviceType(StrEnum):
    SMARTPHONE = "smartphone"
    WEARABLE = "wearable"


class Device(Base):
    __tablename__ = "devices"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid4()))
    name: Mapped[str] = mapped_column(String)
    device_type: Mapped[DeviceType] = mapped_column(
        Enum(
            DeviceType, values_callable=lambda enum: [member.value for member in enum],
            native_enum=False, create_constraint=True,
        )
    )
    is_active: Mapped[bool] = mapped_column(default=True)
