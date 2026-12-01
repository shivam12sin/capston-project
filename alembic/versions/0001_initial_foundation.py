"""Initial Phase 1 foundation schema (non-destructive for existing SQLite tables).

Revision ID: 0001_initial_foundation
Revises:
Create Date: 2026-12-01
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial_foundation"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _existing_tables() -> set[str]:
    bind = op.get_bind()
    return set(sa.inspect(bind).get_table_names())


def upgrade() -> None:
    existing = _existing_tables()

    if "doctors" not in existing:
        op.create_table(
            "doctors",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("email", sa.String(255), nullable=False, unique=True),
            sa.Column("full_name", sa.String(120), nullable=False),
            sa.Column("specialty", sa.String(120), nullable=False, server_default=""),
            sa.Column("password_hash", sa.Text(), nullable=False),
            sa.Column("created_at_utc", sa.String(64), nullable=False),
        )

    if "sessions" not in existing:
        op.create_table(
            "sessions",
            sa.Column("token_hash", sa.String(64), primary_key=True),
            sa.Column(
                "doctor_id",
                sa.String(64),
                sa.ForeignKey("doctors.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("created_at_utc", sa.String(64), nullable=False),
            sa.Column("expires_at_utc", sa.String(64), nullable=False),
            sa.Column("revoked", sa.Integer(), nullable=False, server_default="0"),
        )
        op.create_index("idx_sessions_doctor", "sessions", ["doctor_id"])

    if "encrypted_reports" not in existing:
        op.create_table(
            "encrypted_reports",
            sa.Column("report_id", sa.String(64), primary_key=True),
            sa.Column("record_id", sa.String(120), nullable=False),
            sa.Column("sender_doctor_id", sa.String(64), sa.ForeignKey("doctors.id"), nullable=False),
            sa.Column("recipient_doctor_id", sa.String(64), sa.ForeignKey("doctors.id"), nullable=False),
            sa.Column("schema_version", sa.String(16), nullable=False),
            sa.Column("payload_type", sa.String(32), nullable=False),
            sa.Column("target_class", sa.String(16), nullable=False),
            sa.Column("nonce_b64", sa.Text(), nullable=False),
            sa.Column("ciphertext_b64", sa.Text(), nullable=False),
            sa.Column("aad_b64", sa.Text(), nullable=False),
            sa.Column("status", sa.String(32), nullable=False, server_default="sent"),
            sa.Column("sent_at_utc", sa.String(64), nullable=False),
            sa.Column("acknowledged_at_utc", sa.String(64), nullable=True),
        )
        op.create_index("idx_reports_recipient", "encrypted_reports", ["recipient_doctor_id", "sent_at_utc"])
        op.create_index("idx_reports_sender", "encrypted_reports", ["sender_doctor_id", "sent_at_utc"])

    if "audit_events" not in existing:
        op.create_table(
            "audit_events",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("event_type", sa.String(64), nullable=False),
            sa.Column(
                "actor_doctor_id",
                sa.String(64),
                sa.ForeignKey("doctors.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("report_id", sa.String(64), nullable=True),
            sa.Column("detail", sa.Text(), nullable=True),
            sa.Column("created_at_utc", sa.String(64), nullable=False),
        )
        op.create_index("idx_audit_actor", "audit_events", ["actor_doctor_id", "created_at_utc"])
        op.create_index("idx_audit_report", "audit_events", ["report_id"])

    if "clinics" not in existing:
        op.create_table(
            "clinics",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("name", sa.String(160), nullable=False),
            sa.Column("join_code_hash", sa.Text(), nullable=False),
            sa.Column("created_by_doctor_id", sa.String(64), sa.ForeignKey("doctors.id"), nullable=False),
            sa.Column("created_at_utc", sa.String(64), nullable=False),
        )
        op.create_index("idx_clinics_name", "clinics", ["name"])

    if "clinic_memberships" not in existing:
        op.create_table(
            "clinic_memberships",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column(
                "clinic_id",
                sa.String(64),
                sa.ForeignKey("clinics.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "doctor_id",
                sa.String(64),
                sa.ForeignKey("doctors.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("role", sa.String(32), nullable=False, server_default="member"),
            sa.Column("status", sa.String(32), nullable=False, server_default="active"),
            sa.Column("joined_at_utc", sa.String(64), nullable=False),
            sa.UniqueConstraint("clinic_id", "doctor_id", name="uq_clinic_doctor_membership"),
        )
        op.create_index("idx_clinic_memberships_doctor", "clinic_memberships", ["doctor_id"])

    if "patients" not in existing:
        op.create_table(
            "patients",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column(
                "clinic_id",
                sa.String(64),
                sa.ForeignKey("clinics.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("created_by_doctor_id", sa.String(64), sa.ForeignKey("doctors.id"), nullable=False),
            sa.Column("patient_code", sa.String(64), nullable=False),
            sa.Column("full_name", sa.String(160), nullable=False),
            sa.Column("date_of_birth", sa.String(32), nullable=True),
            sa.Column("sex", sa.String(16), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_at_utc", sa.String(64), nullable=False),
            sa.UniqueConstraint("clinic_id", "patient_code", name="uq_clinic_patient_code"),
        )
        op.create_index("idx_patients_clinic", "patients", ["clinic_id"])

    if "ecg_studies" not in existing:
        op.create_table(
            "ecg_studies",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column(
                "patient_id",
                sa.String(64),
                sa.ForeignKey("patients.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "clinic_id",
                sa.String(64),
                sa.ForeignKey("clinics.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("uploaded_by_doctor_id", sa.String(64), sa.ForeignKey("doctors.id"), nullable=False),
            sa.Column("record_label", sa.String(120), nullable=False),
            sa.Column("sampling_rate_hz", sa.Integer(), nullable=False, server_default="100"),
            sa.Column("num_samples", sa.Integer(), nullable=False, server_default="1000"),
            sa.Column("storage_key", sa.Text(), nullable=False),
            sa.Column("checksum_sha256", sa.String(64), nullable=False),
            sa.Column("created_at_utc", sa.String(64), nullable=False),
        )
        op.create_index("idx_ecg_studies_patient", "ecg_studies", ["patient_id", "created_at_utc"])
        op.create_index("idx_ecg_studies_clinic", "ecg_studies", ["clinic_id"])

    if "predictions" not in existing:
        op.create_table(
            "predictions",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column(
                "study_id",
                sa.String(64),
                sa.ForeignKey("ecg_studies.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("model_name", sa.String(80), nullable=False),
            sa.Column("temperature", sa.Float(), nullable=False),
            sa.Column("decision_threshold", sa.Float(), nullable=False),
            sa.Column("raw_probs_json", sa.Text(), nullable=False),
            sa.Column("calibrated_probs_json", sa.Text(), nullable=False),
            sa.Column("binary_preds_json", sa.Text(), nullable=False),
            sa.Column("latency_ms", sa.Float(), nullable=False),
            sa.Column("created_at_utc", sa.String(64), nullable=False),
        )
        op.create_index("idx_predictions_study", "predictions", ["study_id"])

    if "explanations" not in existing:
        op.create_table(
            "explanations",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column(
                "prediction_id",
                sa.String(64),
                sa.ForeignKey("predictions.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("target_class", sa.String(16), nullable=False),
            sa.Column("heatmap_storage_key", sa.Text(), nullable=False),
            sa.Column("peak_activation_time_s", sa.Float(), nullable=False),
            sa.Column("top_leads_json", sa.Text(), nullable=False),
            sa.Column("created_at_utc", sa.String(64), nullable=False),
        )
        op.create_index("idx_explanations_prediction", "explanations", ["prediction_id"])

    if "medical_reports" not in existing:
        op.create_table(
            "medical_reports",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column(
                "study_id",
                sa.String(64),
                sa.ForeignKey("ecg_studies.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "patient_id",
                sa.String(64),
                sa.ForeignKey("patients.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "clinic_id",
                sa.String(64),
                sa.ForeignKey("clinics.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("author_doctor_id", sa.String(64), sa.ForeignKey("doctors.id"), nullable=False),
            sa.Column("report_scope", sa.String(32), nullable=False),
            sa.Column("doctor_notes", sa.Text(), nullable=True),
            sa.Column("pdf_storage_key", sa.Text(), nullable=True),
            sa.Column("schema_version", sa.String(16), nullable=False, server_default="2.0.0"),
            sa.Column("created_at_utc", sa.String(64), nullable=False),
        )
        op.create_index("idx_medical_reports_patient", "medical_reports", ["patient_id"])
        op.create_index("idx_medical_reports_clinic", "medical_reports", ["clinic_id"])
        op.create_index("idx_medical_reports_study", "medical_reports", ["study_id"])

    if "report_shares" not in existing:
        op.create_table(
            "report_shares",
            sa.Column("report_id", sa.String(64), primary_key=True),
            sa.Column(
                "medical_report_id",
                sa.String(64),
                sa.ForeignKey("medical_reports.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("sender_doctor_id", sa.String(64), sa.ForeignKey("doctors.id"), nullable=False),
            sa.Column("recipient_doctor_id", sa.String(64), sa.ForeignKey("doctors.id"), nullable=False),
            sa.Column("wrapped_dek_b64", sa.Text(), nullable=False),
            sa.Column("nonce_b64", sa.Text(), nullable=False),
            sa.Column("ciphertext_b64", sa.Text(), nullable=False),
            sa.Column("aad_b64", sa.Text(), nullable=False),
            sa.Column("status", sa.String(32), nullable=False, server_default="sent"),
            sa.Column("sent_at_utc", sa.String(64), nullable=False),
            sa.Column("acknowledged_at_utc", sa.String(64), nullable=True),
        )
        op.create_index("idx_report_shares_recipient", "report_shares", ["recipient_doctor_id", "sent_at_utc"])
        op.create_index("idx_report_shares_sender", "report_shares", ["sender_doctor_id", "sent_at_utc"])


def downgrade() -> None:
    existing = _existing_tables()
    for table_name in [
        "report_shares",
        "medical_reports",
        "explanations",
        "predictions",
        "ecg_studies",
        "patients",
        "clinic_memberships",
        "clinics",
    ]:
        if table_name in existing:
            op.drop_table(table_name)
