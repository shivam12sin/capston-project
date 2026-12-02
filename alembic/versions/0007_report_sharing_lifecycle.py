"""Add Phase 6A doctor status and report_shares sharing lifecycle, KEK versioning, and snapshots.

Revision ID: 0007_report_sharing_lifecycle
Revises: 0006_unique_report_per_prediction
Create Date: 2026-12-02
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0007_report_sharing_lifecycle"
down_revision: Union[str, Sequence[str], None] = "0006_unique_report_per_prediction"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _column_names(table_name: str) -> set[str]:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    return {col["name"] for col in inspector.get_columns(table_name)}


def _index_names(table_name: str) -> set[str]:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    return {idx["name"] for idx in inspector.get_indexes(table_name)}


def upgrade() -> None:
    bind = op.get_bind()
    is_sqlite = bind.dialect.name == "sqlite"
    if is_sqlite:
        op.execute("PRAGMA foreign_keys=OFF")
        if bind.execute(sa.text("PRAGMA foreign_keys")).scalar() != 0:
            raise RuntimeError("Cannot disable SQLite foreign_keys inside an active transaction.")
    try:
        naming = {
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
        }

        doc_cols = _column_names("doctors")
        with op.batch_alter_table("doctors", naming_convention=naming) as batch_op:
            if "status" not in doc_cols:
                batch_op.add_column(
                    sa.Column("status", sa.String(24), nullable=False, server_default="active")
                )
            if "deactivated_at_utc" not in doc_cols:
                batch_op.add_column(sa.Column("deactivated_at_utc", sa.String(64), nullable=True))
            batch_op.create_check_constraint(
                "ck_doctors_status",
                "status IN ('active', 'inactive')",
            )

        share_cols = _column_names("report_shares")
        with op.batch_alter_table("report_shares", naming_convention=naming) as batch_op:
            if "source_clinic_id" not in share_cols:
                batch_op.add_column(
                    sa.Column(
                        "source_clinic_id",
                        sa.String(64),
                        sa.ForeignKey(
                            "clinics.id",
                            name="fk_report_shares_source_clinic_id_clinics",
                            ondelete="SET NULL",
                        ),
                        nullable=True,
                    )
                )
            if "kek_version" not in share_cols:
                batch_op.add_column(
                    sa.Column("kek_version", sa.String(16), nullable=False, server_default="v1")
                )
            if "report_version_snapshot" not in share_cols:
                batch_op.add_column(sa.Column("report_version_snapshot", sa.Integer(), nullable=True))
            if "report_pdf_checksum_sha256" not in share_cols:
                batch_op.add_column(
                    sa.Column("report_pdf_checksum_sha256", sa.String(64), nullable=True)
                )
            if "pdf_snapshot_storage_key" not in share_cols:
                batch_op.add_column(sa.Column("pdf_snapshot_storage_key", sa.Text(), nullable=True))
            if "pdf_nonce_b64" not in share_cols:
                batch_op.add_column(sa.Column("pdf_nonce_b64", sa.Text(), nullable=True))
            if "share_note" not in share_cols:
                batch_op.add_column(sa.Column("share_note", sa.Text(), nullable=True))
            if "include_pdf" not in share_cols:
                batch_op.add_column(
                    sa.Column("include_pdf", sa.Boolean(), nullable=False, server_default=sa.true())
                )
            if "idempotency_key" not in share_cols:
                batch_op.add_column(sa.Column("idempotency_key", sa.String(128), nullable=True))
            if "request_hash" not in share_cols:
                batch_op.add_column(sa.Column("request_hash", sa.String(64), nullable=True))
            if "expires_at_utc" not in share_cols:
                batch_op.add_column(sa.Column("expires_at_utc", sa.String(64), nullable=True))
            if "revoked_at_utc" not in share_cols:
                batch_op.add_column(sa.Column("revoked_at_utc", sa.String(64), nullable=True))
            if "revoked_by_doctor_id" not in share_cols:
                batch_op.add_column(
                    sa.Column(
                        "revoked_by_doctor_id",
                        sa.String(64),
                        sa.ForeignKey(
                            "doctors.id",
                            name="fk_report_shares_revoked_by_doctor_id_doctors",
                            ondelete="SET NULL",
                        ),
                        nullable=True,
                    )
                )
            if "last_accessed_at_utc" not in share_cols:
                batch_op.add_column(sa.Column("last_accessed_at_utc", sa.String(64), nullable=True))
            if "version" not in share_cols:
                batch_op.add_column(
                    sa.Column("version", sa.Integer(), nullable=False, server_default="1")
                )
            batch_op.create_check_constraint(
                "ck_report_shares_status",
                "status IN ('sent', 'acknowledged', 'revoked', 'expired')",
            )

        share_indexes = _index_names("report_shares")
        if "idx_report_shares_medical_report" not in share_indexes:
            op.create_index(
                "idx_report_shares_medical_report", "report_shares", ["medical_report_id"]
            )
        if "uq_report_shares_idempotency" not in share_indexes:
            op.create_index(
                "uq_report_shares_idempotency",
                "report_shares",
                ["medical_report_id", "sender_doctor_id", "recipient_doctor_id", "idempotency_key"],
                unique=True,
                sqlite_where=sa.text("idempotency_key IS NOT NULL"),
                postgresql_where=sa.text("idempotency_key IS NOT NULL"),
            )
        if "uq_report_shares_active_recipient" not in share_indexes:
            op.create_index(
                "uq_report_shares_active_recipient",
                "report_shares",
                ["medical_report_id", "recipient_doctor_id"],
                unique=True,
                sqlite_where=sa.text("status IN ('sent', 'acknowledged')"),
                postgresql_where=sa.text("status IN ('sent', 'acknowledged')"),
            )
    finally:
        if is_sqlite:
            op.execute("PRAGMA foreign_keys=ON")


def downgrade() -> None:
    bind = op.get_bind()
    is_sqlite = bind.dialect.name == "sqlite"
    if is_sqlite:
        op.execute("PRAGMA foreign_keys=OFF")
        if bind.execute(sa.text("PRAGMA foreign_keys")).scalar() != 0:
            raise RuntimeError("Cannot disable SQLite foreign_keys inside an active transaction.")
    try:
        naming = {
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
        }
        share_indexes = _index_names("report_shares")
        for idx_name in (
            "uq_report_shares_active_recipient",
            "uq_report_shares_idempotency",
            "idx_report_shares_medical_report",
        ):
            if idx_name in share_indexes:
                op.drop_index(idx_name, table_name="report_shares")

        share_cols = _column_names("report_shares")
        with op.batch_alter_table("report_shares", naming_convention=naming) as batch_op:
            batch_op.drop_constraint("ck_report_shares_status", type_="check")
            for col_name in [
                "version",
                "last_accessed_at_utc",
                "revoked_by_doctor_id",
                "revoked_at_utc",
                "expires_at_utc",
                "request_hash",
                "idempotency_key",
                "include_pdf",
                "share_note",
                "pdf_nonce_b64",
                "pdf_snapshot_storage_key",
                "report_pdf_checksum_sha256",
                "report_version_snapshot",
                "kek_version",
                "source_clinic_id",
            ]:
                if col_name in share_cols:
                    batch_op.drop_column(col_name)

        doc_cols = _column_names("doctors")
        with op.batch_alter_table("doctors", naming_convention=naming) as batch_op:
            batch_op.drop_constraint("ck_doctors_status", type_="check")
            for col_name in ["deactivated_at_utc", "status"]:
                if col_name in doc_cols:
                    batch_op.drop_column(col_name)
    finally:
        if is_sqlite:
            op.execute("PRAGMA foreign_keys=ON")
