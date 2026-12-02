"""Add Phase 5A medical report review lifecycle, AI links, PDF metadata, and optimistic version.

Revision ID: 0005_medical_reports_lifecycle
Revises: 0004_persistent_ai_analyses
Create Date: 2026-12-02
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0005_medical_reports_lifecycle"
down_revision: Union[str, Sequence[str], None] = "0004_persistent_ai_analyses"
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
        cols = _column_names("medical_reports")
        naming = {
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
        }
        with op.batch_alter_table("medical_reports", naming_convention=naming) as batch_op:
            if "prediction_id" not in cols:
                batch_op.add_column(
                    sa.Column(
                        "prediction_id",
                        sa.String(64),
                        sa.ForeignKey(
                            "predictions.id",
                            name="fk_medical_reports_prediction_id_predictions",
                            ondelete="RESTRICT",
                        ),
                        nullable=True,
                    )
                )
            if "explanation_id" not in cols:
                batch_op.add_column(
                    sa.Column(
                        "explanation_id",
                        sa.String(64),
                        sa.ForeignKey(
                            "explanations.id",
                            name="fk_medical_reports_explanation_id_explanations",
                            ondelete="SET NULL",
                        ),
                        nullable=True,
                    )
                )
            if "status" not in cols:
                batch_op.add_column(
                    sa.Column("status", sa.String(24), nullable=False, server_default="DRAFT")
                )
            if "clinical_interpretation" not in cols:
                batch_op.add_column(sa.Column("clinical_interpretation", sa.Text(), nullable=True))
            if "recommendations" not in cols:
                batch_op.add_column(sa.Column("recommendations", sa.Text(), nullable=True))
            if "reviewed_by_doctor_id" not in cols:
                batch_op.add_column(
                    sa.Column(
                        "reviewed_by_doctor_id",
                        sa.String(64),
                        sa.ForeignKey(
                            "doctors.id",
                            name="fk_medical_reports_reviewed_by_doctor_id_doctors",
                            ondelete="SET NULL",
                        ),
                        nullable=True,
                    )
                )
            if "reviewed_at_utc" not in cols:
                batch_op.add_column(sa.Column("reviewed_at_utc", sa.String(64), nullable=True))
            if "finalized_by_doctor_id" not in cols:
                batch_op.add_column(
                    sa.Column(
                        "finalized_by_doctor_id",
                        sa.String(64),
                        sa.ForeignKey(
                            "doctors.id",
                            name="fk_medical_reports_finalized_by_doctor_id_doctors",
                            ondelete="SET NULL",
                        ),
                        nullable=True,
                    )
                )
            if "finalized_at_utc" not in cols:
                batch_op.add_column(sa.Column("finalized_at_utc", sa.String(64), nullable=True))
            if "pdf_checksum_sha256" not in cols:
                batch_op.add_column(sa.Column("pdf_checksum_sha256", sa.String(64), nullable=True))
            if "pdf_generated_at_utc" not in cols:
                batch_op.add_column(sa.Column("pdf_generated_at_utc", sa.String(64), nullable=True))
            if "version" not in cols:
                batch_op.add_column(
                    sa.Column("version", sa.Integer(), nullable=False, server_default="1")
                )
            if "updated_at_utc" not in cols:
                batch_op.add_column(sa.Column("updated_at_utc", sa.String(64), nullable=True))

            batch_op.create_check_constraint(
                "ck_medical_reports_status",
                "status IN ('DRAFT', 'REVIEWED', 'FINALIZED')",
            )

        indexes = _index_names("medical_reports")
        if "idx_medical_reports_prediction" not in indexes:
            op.create_index("idx_medical_reports_prediction", "medical_reports", ["prediction_id"])
        if "idx_medical_reports_study_status" not in indexes:
            op.create_index(
                "idx_medical_reports_study_status", "medical_reports", ["study_id", "status"]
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
        indexes = _index_names("medical_reports")
        for idx_name in ("idx_medical_reports_study_status", "idx_medical_reports_prediction"):
            if idx_name in indexes:
                op.drop_index(idx_name, table_name="medical_reports")

        cols = _column_names("medical_reports")
        naming = {
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
        }
        with op.batch_alter_table("medical_reports", naming_convention=naming) as batch_op:
            batch_op.drop_constraint("ck_medical_reports_status", type_="check")
            for col_name in [
                "updated_at_utc",
                "version",
                "pdf_generated_at_utc",
                "pdf_checksum_sha256",
                "finalized_at_utc",
                "finalized_by_doctor_id",
                "reviewed_at_utc",
                "reviewed_by_doctor_id",
                "recommendations",
                "clinical_interpretation",
                "status",
                "explanation_id",
                "prediction_id",
            ]:
                if col_name in cols:
                    batch_op.drop_column(col_name)
    finally:
        if is_sqlite:
            op.execute("PRAGMA foreign_keys=ON")
