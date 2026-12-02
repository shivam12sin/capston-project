"""Add clinic description/updated_at and patient soft-archiving fields.

Revision ID: 0002_clinic_and_patient_fields
Revises: 0001_initial_foundation
Create Date: 2026-12-02
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_clinic_and_patient_fields"
down_revision: Union[str, Sequence[str], None] = "0001_initial_foundation"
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
    clinic_cols = _column_names("clinics")
    with op.batch_alter_table("clinics") as batch_op:
        if "description" not in clinic_cols:
            batch_op.add_column(sa.Column("description", sa.Text(), nullable=True))
        if "updated_at_utc" not in clinic_cols:
            batch_op.add_column(sa.Column("updated_at_utc", sa.String(64), nullable=True))

    patient_cols = _column_names("patients")
    patient_idxs = _index_names("patients")
    with op.batch_alter_table("patients") as batch_op:
        if "is_archived" not in patient_cols:
            batch_op.add_column(
                sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false())
            )
        if "archived_at_utc" not in patient_cols:
            batch_op.add_column(sa.Column("archived_at_utc", sa.String(64), nullable=True))
        if "updated_at_utc" not in patient_cols:
            batch_op.add_column(sa.Column("updated_at_utc", sa.String(64), nullable=True))
        if "idx_patients_clinic_archived" not in patient_idxs:
            batch_op.create_index(
                "idx_patients_clinic_archived",
                ["clinic_id", "is_archived", "full_name"],
            )


def downgrade() -> None:
    patient_cols = _column_names("patients")
    patient_idxs = _index_names("patients")
    with op.batch_alter_table("patients") as batch_op:
        if "idx_patients_clinic_archived" in patient_idxs:
            batch_op.drop_index("idx_patients_clinic_archived")
        if "updated_at_utc" in patient_cols:
            batch_op.drop_column("updated_at_utc")
        if "archived_at_utc" in patient_cols:
            batch_op.drop_column("archived_at_utc")
        if "is_archived" in patient_cols:
            batch_op.drop_column("is_archived")

    clinic_cols = _column_names("clinics")
    with op.batch_alter_table("clinics") as batch_op:
        if "updated_at_utc" in clinic_cols:
            batch_op.drop_column("updated_at_utc")
        if "description" in clinic_cols:
            batch_op.drop_column("description")
