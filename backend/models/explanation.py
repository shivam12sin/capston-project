"""Explanation (Grad-CAM) ORM model."""

from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import Base


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Explanation(Base):
    __tablename__ = "explanations"
    __table_args__ = (Index("idx_explanations_prediction", "prediction_id"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    prediction_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("predictions.id", ondelete="CASCADE"), nullable=False
    )
    target_class: Mapped[str] = mapped_column(String(16), nullable=False)
    heatmap_storage_key: Mapped[str] = mapped_column(Text, nullable=False)
    peak_activation_time_s: Mapped[float] = mapped_column(Float, nullable=False)
    top_leads_json: Mapped[str] = mapped_column(Text, nullable=False)
    model_name: Mapped[str] = mapped_column(String(80), nullable=False, default="Baseline 1D CNN")
    model_version: Mapped[str] = mapped_column(String(80), nullable=False, default="baseline_1dcnn_best.pt")
    lead_names_json: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default='["I","II","III","aVR","aVL","aVF","V1","V2","V3","V4","V5","V6"]',
    )
    num_samples: Mapped[int] = mapped_column(Integer, nullable=False, default=1000)
    sampling_rate_hz: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    peak_sample_index: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    window_evaluated_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    explanation_storage_format: Mapped[str] = mapped_column(String(32), nullable=False, default="npy")
    created_at_utc: Mapped[str] = mapped_column(String(64), nullable=False, default=_utc_now_iso)
