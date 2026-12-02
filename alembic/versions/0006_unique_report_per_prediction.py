"""Enforce unique MedicalReport per non-null prediction_id.

Revision ID: 0006_unique_report_per_prediction
Revises: 0005_medical_reports_lifecycle
Create Date: 2026-12-02
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0006_unique_report_per_prediction"
down_revision: Union[str, Sequence[str], None] = "0005_medical_reports_lifecycle"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _index_names(table_name: str) -> set[str]:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    return {idx["name"] for idx in inspector.get_indexes(table_name)}


def upgrade() -> None:
    indexes = _index_names("medical_reports")
    if "uq_medical_reports_prediction" not in indexes:
        op.create_index(
            "uq_medical_reports_prediction",
            "medical_reports",
            ["prediction_id"],
            unique=True,
            sqlite_where=sa.text("prediction_id IS NOT NULL"),
            postgresql_where=sa.text("prediction_id IS NOT NULL"),
        )


def downgrade() -> None:
    indexes = _index_names("medical_reports")
    if "uq_medical_reports_prediction" in indexes:
        op.drop_index("uq_medical_reports_prediction", table_name="medical_reports")
