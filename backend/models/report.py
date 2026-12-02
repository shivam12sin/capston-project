"""MedicalReport ORM model."""

from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base

REPORT_STATUSES = ("DRAFT", "REVIEWED", "FINALIZED")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class MedicalReport(Base):
    __tablename__ = "medical_reports"
    __table_args__ = (
        Index("idx_medical_reports_patient", "patient_id"),
        Index("idx_medical_reports_clinic", "clinic_id"),
        Index("idx_medical_reports_study", "study_id"),
        Index("idx_medical_reports_prediction", "prediction_id"),
        Index("idx_medical_reports_study_status", "study_id", "status"),
        Index(
            "uq_medical_reports_prediction",
            "prediction_id",
            unique=True,
            sqlite_where=text("prediction_id IS NOT NULL"),
            postgresql_where=text("prediction_id IS NOT NULL"),
        ),
        CheckConstraint("status IN ('DRAFT', 'REVIEWED', 'FINALIZED')", name="ck_medical_reports_status"),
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
    prediction_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("predictions.id", ondelete="RESTRICT"), nullable=True
    )
    explanation_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("explanations.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="DRAFT")
    report_scope: Mapped[str] = mapped_column(String(32), nullable=False)
    clinical_interpretation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    recommendations: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    doctor_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reviewed_by_doctor_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("doctors.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at_utc: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    finalized_by_doctor_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("doctors.id", ondelete="SET NULL"), nullable=True
    )
    finalized_at_utc: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    pdf_storage_key: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    pdf_checksum_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    pdf_generated_at_utc: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    schema_version: Mapped[str] = mapped_column(String(16), nullable=False, default="2.0.0")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at_utc: Mapped[str] = mapped_column(String(64), nullable=False, default=_utc_now_iso)
    updated_at_utc: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    __mapper_args__ = {"version_id_col": version}

    # Read-only convenience relationships (explicit foreign_keys due to multiple doctor FKs)
    study = relationship("ECGStudy", foreign_keys=[study_id], viewonly=True)
    patient = relationship("Patient", foreign_keys=[patient_id], viewonly=True)
    clinic = relationship("Clinic", foreign_keys=[clinic_id], viewonly=True)
    author_doctor = relationship("Doctor", foreign_keys=[author_doctor_id], viewonly=True)
    prediction = relationship("Prediction", foreign_keys=[prediction_id], viewonly=True)
    explanation = relationship("Explanation", foreign_keys=[explanation_id], viewonly=True)
    reviewed_by_doctor = relationship("Doctor", foreign_keys=[reviewed_by_doctor_id], viewonly=True)
    finalized_by_doctor = relationship("Doctor", foreign_keys=[finalized_by_doctor_id], viewonly=True)
