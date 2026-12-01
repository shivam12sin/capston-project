"""Explanation (Grad-CAM) ORM model."""

from datetime import datetime, timezone
from sqlalchemy import Float, ForeignKey, Index, String, Text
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
    created_at_utc: Mapped[str] = mapped_column(String(64), nullable=False, default=_utc_now_iso)
