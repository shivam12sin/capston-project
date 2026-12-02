"""ECGStudy ORM model."""

from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import Boolean, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import Base


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class ECGStudy(Base):
    __tablename__ = "ecg_studies"
    __table_args__ = (
        Index("idx_ecg_studies_patient", "patient_id", "created_at_utc"),
        Index("idx_ecg_studies_clinic", "clinic_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    patient_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("patients.id", ondelete="CASCADE"), nullable=False
    )
    clinic_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("clinics.id", ondelete="CASCADE"), nullable=False
    )
    uploaded_by_doctor_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("doctors.id"), nullable=False
    )
    record_label: Mapped[str] = mapped_column(String(120), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False, default="unknown")
    source_format: Mapped[str] = mapped_column(String(32), nullable=False, default="json")
    content_type: Mapped[str] = mapped_column(String(120), nullable=False, default="application/octet-stream")
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sampling_rate_hz: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    num_samples: Mapped[int] = mapped_column(Integer, nullable=False, default=1000)
    storage_key: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_storage_key: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    checksum_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    ai_analyzable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    validation_status: Mapped[str] = mapped_column(String(32), nullable=False, default="valid")
    recording_metadata_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    created_at_utc: Mapped[str] = mapped_column(String(64), nullable=False, default=_utc_now_iso)
