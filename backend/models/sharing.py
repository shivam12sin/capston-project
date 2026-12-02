"""ReportShare and legacy EncryptedReport ORM models."""

from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import Base

SHARE_STATUSES = ("sent", "acknowledged", "revoked", "expired")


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
    """Phase 6 report_shares model linked to finalized MedicalReport with wrapped DEK & snapshots."""

    __tablename__ = "report_shares"
    __table_args__ = (
        Index("idx_report_shares_recipient", "recipient_doctor_id", "sent_at_utc"),
        Index("idx_report_shares_sender", "sender_doctor_id", "sent_at_utc"),
        Index("idx_report_shares_medical_report", "medical_report_id"),
        Index(
            "uq_report_shares_idempotency",
            "medical_report_id",
            "sender_doctor_id",
            "recipient_doctor_id",
            "idempotency_key",
            unique=True,
            sqlite_where=text("idempotency_key IS NOT NULL"),
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
        Index(
            "uq_report_shares_active_recipient",
            "medical_report_id",
            "recipient_doctor_id",
            unique=True,
            sqlite_where=text("status IN ('sent', 'acknowledged')"),
            postgresql_where=text("status IN ('sent', 'acknowledged')"),
        ),
        CheckConstraint(
            "status IN ('sent', 'acknowledged', 'revoked', 'expired')",
            name="ck_report_shares_status",
        ),
    )

    report_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    medical_report_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("medical_reports.id", ondelete="SET NULL"), nullable=True
    )
    source_clinic_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("clinics.id", ondelete="SET NULL"), nullable=True
    )
    sender_doctor_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("doctors.id"), nullable=False
    )
    recipient_doctor_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("doctors.id"), nullable=False
    )
    kek_version: Mapped[str] = mapped_column(String(16), nullable=False, default="v1")
    wrapped_dek_b64: Mapped[str] = mapped_column(Text, nullable=False)
    nonce_b64: Mapped[str] = mapped_column(Text, nullable=False)
    ciphertext_b64: Mapped[str] = mapped_column(Text, nullable=False)
    aad_b64: Mapped[str] = mapped_column(Text, nullable=False)
    report_version_snapshot: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    report_pdf_checksum_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    pdf_snapshot_storage_key: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    pdf_nonce_b64: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    share_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    include_pdf: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    request_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="sent")
    sent_at_utc: Mapped[str] = mapped_column(String(64), nullable=False, default=_utc_now_iso)
    expires_at_utc: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    acknowledged_at_utc: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    revoked_at_utc: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    revoked_by_doctor_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("doctors.id", ondelete="SET NULL"), nullable=True
    )
    last_accessed_at_utc: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    __mapper_args__ = {"version_id_col": version}
