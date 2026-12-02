"""Add Phase 4B persistent AI analysis and Grad-CAM metadata fields.

Revision ID: 0004_persistent_ai_analyses
Revises: 0003_ecg_study_ingestion_fields
Create Date: 2026-12-02
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004_persistent_ai_analyses"
down_revision: Union[str, Sequence[str], None] = "0003_ecg_study_ingestion_fields"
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
        pred_cols = _column_names("predictions")
        with op.batch_alter_table("predictions") as batch_op:
            if "patient_id" not in pred_cols:
                batch_op.add_column(sa.Column("patient_id", sa.String(64), nullable=True))
            if "clinic_id" not in pred_cols:
                batch_op.add_column(sa.Column("clinic_id", sa.String(64), nullable=True))
            if "requested_by_doctor_id" not in pred_cols:
                batch_op.add_column(sa.Column("requested_by_doctor_id", sa.String(64), nullable=True))
            if "status" not in pred_cols:
                batch_op.add_column(
                    sa.Column("status", sa.String(24), nullable=False, server_default="COMPLETED")
                )
            if "predicted_class" not in pred_cols:
                batch_op.add_column(sa.Column("predicted_class", sa.String(16), nullable=True))
            for col in ("prob_norm", "prob_mi", "prob_sttc", "prob_cd", "prob_hyp"):
                if col not in pred_cols:
                    batch_op.add_column(sa.Column(col, sa.Float(), nullable=True))
            if "model_version" not in pred_cols:
                batch_op.add_column(
                    sa.Column(
                        "model_version",
                        sa.String(80),
                        nullable=False,
                        server_default="baseline_1dcnn_best.pt",
                    )
                )
            if "model_config_json" not in pred_cols:
                batch_op.add_column(sa.Column("model_config_json", sa.Text(), nullable=True))
            if "idempotency_key" not in pred_cols:
                batch_op.add_column(sa.Column("idempotency_key", sa.String(128), nullable=True))
            if "error_message" not in pred_cols:
                batch_op.add_column(sa.Column("error_message", sa.Text(), nullable=True))
            if "completed_at_utc" not in pred_cols:
                batch_op.add_column(sa.Column("completed_at_utc", sa.String(64), nullable=True))

            # Allow PENDING/PROCESSING/FAILED rows before prediction values exist
            for nullable_col, col_type in [
                ("temperature", sa.Float()),
                ("decision_threshold", sa.Float()),
                ("raw_probs_json", sa.Text()),
                ("calibrated_probs_json", sa.Text()),
                ("binary_preds_json", sa.Text()),
                ("latency_ms", sa.Float()),
            ]:
                if nullable_col in pred_cols:
                    batch_op.alter_column(nullable_col, existing_type=col_type, nullable=True)

        pred_indexes = _index_names("predictions")
        if "idx_predictions_patient" not in pred_indexes:
            op.create_index("idx_predictions_patient", "predictions", ["patient_id"])
        if "idx_predictions_clinic" not in pred_indexes:
            op.create_index("idx_predictions_clinic", "predictions", ["clinic_id"])
        if "idx_predictions_study_status" not in pred_indexes:
            op.create_index("idx_predictions_study_status", "predictions", ["study_id", "status"])
        if "uq_predictions_active_study" not in pred_indexes:
            op.create_index(
                "uq_predictions_active_study",
                "predictions",
                ["study_id"],
                unique=True,
                sqlite_where=sa.text("status IN ('PENDING', 'PROCESSING')"),
                postgresql_where=sa.text("status IN ('PENDING', 'PROCESSING')"),
            )

        exp_cols = _column_names("explanations")
        with op.batch_alter_table("explanations") as batch_op:
            if "model_name" not in exp_cols:
                batch_op.add_column(
                    sa.Column("model_name", sa.String(80), nullable=False, server_default="Baseline 1D CNN")
                )
            if "model_version" not in exp_cols:
                batch_op.add_column(
                    sa.Column(
                        "model_version",
                        sa.String(80),
                        nullable=False,
                        server_default="baseline_1dcnn_best.pt",
                    )
                )
            if "lead_names_json" not in exp_cols:
                batch_op.add_column(
                    sa.Column(
                        "lead_names_json",
                        sa.Text(),
                        nullable=False,
                        server_default='["I","II","III","aVR","aVL","aVF","V1","V2","V3","V4","V5","V6"]',
                    )
                )
            if "num_samples" not in exp_cols:
                batch_op.add_column(
                    sa.Column("num_samples", sa.Integer(), nullable=False, server_default="1000")
                )
            if "sampling_rate_hz" not in exp_cols:
                batch_op.add_column(
                    sa.Column("sampling_rate_hz", sa.Integer(), nullable=False, server_default="100")
                )
            if "peak_sample_index" not in exp_cols:
                batch_op.add_column(sa.Column("peak_sample_index", sa.Integer(), nullable=True))
            if "window_evaluated_json" not in exp_cols:
                batch_op.add_column(sa.Column("window_evaluated_json", sa.Text(), nullable=True))
            if "explanation_storage_format" not in exp_cols:
                batch_op.add_column(
                    sa.Column(
                        "explanation_storage_format",
                        sa.String(32),
                        nullable=False,
                        server_default="npy",
                    )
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
        exp_cols = _column_names("explanations")
        with op.batch_alter_table("explanations") as batch_op:
            for col_name in [
                "explanation_storage_format",
                "window_evaluated_json",
                "peak_sample_index",
                "sampling_rate_hz",
                "num_samples",
                "lead_names_json",
                "model_version",
                "model_name",
            ]:
                if col_name in exp_cols:
                    batch_op.drop_column(col_name)

        pred_indexes = _index_names("predictions")
        for idx_name in (
            "uq_predictions_active_study",
            "idx_predictions_study_status",
            "idx_predictions_clinic",
            "idx_predictions_patient",
        ):
            if idx_name in pred_indexes:
                op.drop_index(idx_name, table_name="predictions")

        pred_cols = _column_names("predictions")
        with op.batch_alter_table("predictions") as batch_op:
            for col_name in [
                "completed_at_utc",
                "error_message",
                "idempotency_key",
                "model_config_json",
                "model_version",
                "prob_hyp",
                "prob_cd",
                "prob_sttc",
                "prob_mi",
                "prob_norm",
                "predicted_class",
                "status",
                "requested_by_doctor_id",
                "clinic_id",
                "patient_id",
            ]:
                if col_name in pred_cols:
                    batch_op.drop_column(col_name)
    finally:
        if is_sqlite:
            op.execute("PRAGMA foreign_keys=ON")
