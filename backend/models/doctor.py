"""Doctor and Session ORM models."""

from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import Base


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Doctor(Base):
    __tablename__ = "doctors"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'inactive')", name="ck_doctors_status"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    specialty: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    deactivated_at_utc: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at_utc: Mapped[str] = mapped_column(String(64), nullable=False, default=_utc_now_iso)


class DoctorSession(Base):
    __tablename__ = "sessions"
    __table_args__ = (Index("idx_sessions_doctor", "doctor_id"),)

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    doctor_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("doctors.id", ondelete="CASCADE"), nullable=False
    )
    created_at_utc: Mapped[str] = mapped_column(String(64), nullable=False, default=_utc_now_iso)
    expires_at_utc: Mapped[str] = mapped_column(String(64), nullable=False)
    revoked: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
