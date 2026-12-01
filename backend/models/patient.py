"""Patient ORM model."""

from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import Base


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Patient(Base):
    __tablename__ = "patients"
    __table_args__ = (
        UniqueConstraint("clinic_id", "patient_code", name="uq_clinic_patient_code"),
        Index("idx_patients_clinic", "clinic_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    clinic_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("clinics.id", ondelete="CASCADE"), nullable=False
    )
    created_by_doctor_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("doctors.id"), nullable=False
    )
    patient_code: Mapped[str] = mapped_column(String(64), nullable=False)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    date_of_birth: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    sex: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at_utc: Mapped[str] = mapped_column(String(64), nullable=False, default=_utc_now_iso)
