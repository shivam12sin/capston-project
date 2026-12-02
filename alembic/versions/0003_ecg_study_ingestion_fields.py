"""Add Phase 4A ECG ingestion metadata and private storage fields to ecg_studies.

Revision ID: 0003_ecg_study_ingestion_fields
Revises: 0002_clinic_and_patient_fields
Create Date: 2026-12-02
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_ecg_study_ingestion_fields"
down_revision: Union[str, Sequence[str], None] = "0002_clinic_and_patient_fields"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _column_names(table_name: str) -> set[str]:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    return {col["name"] for col in inspector.get_columns(table_name)}


def upgrade() -> None:
    cols = _column_names("ecg_studies")
    with op.batch_alter_table("ecg_studies") as batch_op:
        if "original_filename" not in cols:
            batch_op.add_column(
                sa.Column("original_filename", sa.String(255), nullable=False, server_default="unknown")
            )
        if "source_format" not in cols:
            batch_op.add_column(
                sa.Column("source_format", sa.String(32), nullable=False, server_default="json")
            )
        if "content_type" not in cols:
            batch_op.add_column(
                sa.Column(
                    "content_type",
                    sa.String(120),
                    nullable=False,
                    server_default="application/octet-stream",
                )
            )
        if "file_size_bytes" not in cols:
            batch_op.add_column(
                sa.Column("file_size_bytes", sa.Integer(), nullable=False, server_default="0")
            )
        if "normalized_storage_key" not in cols:
            batch_op.add_column(sa.Column("normalized_storage_key", sa.Text(), nullable=True))
        if "ai_analyzable" not in cols:
            batch_op.add_column(
                sa.Column("ai_analyzable", sa.Boolean(), nullable=False, server_default=sa.false())
            )
        if "validation_status" not in cols:
            batch_op.add_column(
                sa.Column("validation_status", sa.String(32), nullable=False, server_default="valid")
            )
        if "recording_metadata_json" not in cols:
            batch_op.add_column(sa.Column("recording_metadata_json", sa.Text(), nullable=True))
        if "status" not in cols:
            batch_op.add_column(
                sa.Column("status", sa.String(32), nullable=False, server_default="active")
            )


def downgrade() -> None:
    cols = _column_names("ecg_studies")
    with op.batch_alter_table("ecg_studies") as batch_op:
        for col_name in [
            "status",
            "recording_metadata_json",
            "validation_status",
            "ai_analyzable",
            "normalized_storage_key",
            "file_size_bytes",
            "content_type",
            "source_format",
            "original_filename",
        ]:
            if col_name in cols:
                batch_op.drop_column(col_name)
