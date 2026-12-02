"""Prediction (Persistent AI Analysis) ORM model."""

from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import Float, ForeignKey, Index, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import Base


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Prediction(Base):
    __tablename__ = "predictions"
    __table_args__ = (
        Index("idx_predictions_study", "study_id"),
        Index("idx_predictions_patient", "patient_id"),
        Index("idx_predictions_clinic", "clinic_id"),
        Index("idx_predictions_study_status", "study_id", "status"),
        Index(
            "uq_predictions_active_study",
            "study_id",
            unique=True,
            sqlite_where=text("status IN ('PENDING', 'PROCESSING')"),
            postgresql_where=text("status IN ('PENDING', 'PROCESSING')"),
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    study_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("ecg_studies.id", ondelete="CASCADE"), nullable=False
    )
    patient_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("patients.id", ondelete="CASCADE"), nullable=True
    )
    clinic_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("clinics.id", ondelete="CASCADE"), nullable=True
    )
    requested_by_doctor_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("doctors.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="COMPLETED")
    predicted_class: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    prob_norm: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    prob_mi: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    prob_sttc: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    prob_cd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    prob_hyp: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    model_name: Mapped[str] = mapped_column(String(80), nullable=False, default="Baseline 1D CNN")
    model_version: Mapped[str] = mapped_column(String(80), nullable=False, default="baseline_1dcnn_best.pt")
    model_config_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    temperature: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    decision_threshold: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    raw_probs_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    calibrated_probs_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    binary_preds_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    latency_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    completed_at_utc: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at_utc: Mapped[str] = mapped_column(String(64), nullable=False, default=_utc_now_iso)
