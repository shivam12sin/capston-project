"""ReportShare and legacy EncryptedReport ORM models."""

from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import Base


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class EncryptedReport(Base):
    """Existing SQLite encrypted_reports table preserved for backward compatibility."""

    __tablename__ = "encrypted_reports"
    __table_args__ = (
        Index("idx_reports_recipient", "recipient_doctor_id", "sent_at_utc"),
        Index("idx_reports_sender", "sender_doctor_id", "sent_at_utc"),
    )

    report_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    record_id: Mapped[str] = mapped_column(String(120), nullable=False)
    sender_doctor_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("doctors.id"), nullable=False
    )
    recipient_doctor_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("doctors.id"), nullable=False
    )
    schema_version: Mapped[str] = mapped_column(String(16), nullable=False)
    payload_type: Mapped[str] = mapped_column(String(32), nullable=False)
    target_class: Mapped[str] = mapped_column(String(16), nullable=False)
    nonce_b64: Mapped[str] = mapped_column(Text, nullable=False)
    ciphertext_b64: Mapped[str] = mapped_column(Text, nullable=False)
    aad_b64: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="sent")
    sent_at_utc: Mapped[str] = mapped_column(String(64), nullable=False, default=_utc_now_iso)
    acknowledged_at_utc: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)


class ReportShare(Base):
    """Target Phase 6 report_shares model linked to medical_reports with wrapped DEK."""

    __tablename__ = "report_shares"
    __table_args__ = (
        Index("idx_report_shares_recipient", "recipient_doctor_id", "sent_at_utc"),
        Index("idx_report_shares_sender", "sender_doctor_id", "sent_at_utc"),
    )

    report_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    medical_report_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("medical_reports.id", ondelete="SET NULL"), nullable=True
    )
    sender_doctor_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("doctors.id"), nullable=False
    )
    recipient_doctor_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("doctors.id"), nullable=False
    )
    wrapped_dek_b64: Mapped[str] = mapped_column(Text, nullable=False)
    nonce_b64: Mapped[str] = mapped_column(Text, nullable=False)
    ciphertext_b64: Mapped[str] = mapped_column(Text, nullable=False)
    aad_b64: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="sent")
    sent_at_utc: Mapped[str] = mapped_column(String(64), nullable=False, default=_utc_now_iso)
    acknowledged_at_utc: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
