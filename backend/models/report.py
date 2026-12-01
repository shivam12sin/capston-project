"""MedicalReport ORM model."""

from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import Base


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class MedicalReport(Base):
    __tablename__ = "medical_reports"
    __table_args__ = (
        Index("idx_medical_reports_patient", "patient_id"),
        Index("idx_medical_reports_clinic", "clinic_id"),
        Index("idx_medical_reports_study", "study_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    study_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("ecg_studies.id", ondelete="CASCADE"), nullable=False
    )
    patient_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("patients.id", ondelete="CASCADE"), nullable=False
    )
    clinic_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("clinics.id", ondelete="CASCADE"), nullable=False
    )
    author_doctor_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("doctors.id"), nullable=False
    )
    report_scope: Mapped[str] = mapped_column(String(32), nullable=False)
    doctor_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    pdf_storage_key: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    schema_version: Mapped[str] = mapped_column(String(16), nullable=False, default="2.0.0")
    created_at_utc: Mapped[str] = mapped_column(String(64), nullable=False, default=_utc_now_iso)
