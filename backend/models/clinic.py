"""Clinic and ClinicMembership ORM models."""

from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import Base


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Clinic(Base):
    __tablename__ = "clinics"
    __table_args__ = (Index("idx_clinics_name", "name"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    join_code_hash: Mapped[str] = mapped_column(Text, nullable=False)
    created_by_doctor_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("doctors.id"), nullable=False
    )
    created_at_utc: Mapped[str] = mapped_column(String(64), nullable=False, default=_utc_now_iso)
    updated_at_utc: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)


class ClinicMembership(Base):
    __tablename__ = "clinic_memberships"
    __table_args__ = (
        UniqueConstraint("clinic_id", "doctor_id", name="uq_clinic_doctor_membership"),
        Index("idx_clinic_memberships_doctor", "doctor_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    clinic_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("clinics.id", ondelete="CASCADE"), nullable=False
    )
    doctor_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("doctors.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="DOCTOR")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    joined_at_utc: Mapped[str] = mapped_column(String(64), nullable=False, default=_utc_now_iso)
