"""Replace report_shares idempotency index with sender-wide uniqueness.

Revision ID: 0008_share_sender_idempotency_index
Revises: 0007_report_sharing_lifecycle
Create Date: 2026-12-02
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0008_share_sender_idempotency_index"
down_revision: Union[str, Sequence[str], None] = "0007_report_sharing_lifecycle"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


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
        indexes = _index_names("report_shares")
        if "uq_report_shares_idempotency" in indexes:
            op.drop_index("uq_report_shares_idempotency", table_name="report_shares")
        if "uq_report_shares_sender_idempotency" not in indexes:
            op.create_index(
                "uq_report_shares_sender_idempotency",
                "report_shares",
                ["sender_doctor_id", "idempotency_key"],
                unique=True,
                sqlite_where=sa.text("idempotency_key IS NOT NULL"),
                postgresql_where=sa.text("idempotency_key IS NOT NULL"),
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
        indexes = _index_names("report_shares")
        if "uq_report_shares_sender_idempotency" in indexes:
            op.drop_index("uq_report_shares_sender_idempotency", table_name="report_shares")
        if "uq_report_shares_idempotency" not in indexes:
            op.create_index(
                "uq_report_shares_idempotency",
                "report_shares",
                ["medical_report_id", "sender_doctor_id", "recipient_doctor_id", "idempotency_key"],
                unique=True,
                sqlite_where=sa.text("idempotency_key IS NOT NULL"),
                postgresql_where=sa.text("idempotency_key IS NOT NULL"),
            )
    finally:
        if is_sqlite:
            op.execute("PRAGMA foreign_keys=ON")
