from enum import StrEnum
from uuid import uuid4

from sqlalchemy import Enum, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class GuardianRole(StrEnum):
    OWNER = "owner"
    VIEWER = "viewer"


class Guardian(Base):
    __tablename__ = "guardians"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid4()))
    email: Mapped[str] = mapped_column(String, unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String)
    name: Mapped[str] = mapped_column(String)


class GuardianDevice(Base):
    __tablename__ = "guardian_devices"

    guardian_id: Mapped[str] = mapped_column(ForeignKey("guardians.id"), primary_key=True)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id"), primary_key=True)
    role: Mapped[GuardianRole] = mapped_column(
        Enum(
            GuardianRole, values_callable=lambda enum: [member.value for member in enum],
            native_enum=False, length=16,
        ),
        default=GuardianRole.OWNER,
        server_default=GuardianRole.OWNER.value,
    )
