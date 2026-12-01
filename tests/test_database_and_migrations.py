"""
Tests for Phase 1 SQLAlchemy 2.x ORM Models, Database Configuration, and Alembic Migrations.
"""

import sqlite3
from datetime import datetime, timezone

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from backend.database import Base, build_engine, get_database_url, get_db, init_db
import backend.models  # noqa: F401


EXPECTED_TABLES = {
    "clinics",
    "doctors",
    "clinic_memberships",
    "sessions",
    "patients",
    "ecg_studies",
    "predictions",
    "explanations",
    "medical_reports",
    "report_shares",
    "encrypted_reports",
    "audit_events",
}


def _make_alembic_cfg(db_url: str) -> Config:
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


def test_sqlalchemy_models_registered():
    registered = set(Base.metadata.tables.keys())
    assert EXPECTED_TABLES.issubset(registered)


def test_database_url_configuration_and_postgres_normalization(tmp_path, monkeypatch):
    db_file = tmp_path / "env_test.db"
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("SQLITE_DB_PATH", str(db_file))
    assert get_database_url().startswith("sqlite:///")

    monkeypatch.setenv("DATABASE_URL", "postgres://user:pass@localhost:5432/ecg_db")
    assert get_database_url() == "postgresql://user:pass@localhost:5432/ecg_db"


def test_get_db_dependency_yields_and_closes_session(tmp_path, monkeypatch):
    db_file = tmp_path / "dep_test.db"
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("SQLITE_DB_PATH", str(db_file))

    gen = get_db()
    session = next(gen)
    assert session is not None
    try:
        next(gen)
    except StopIteration:
        pass


def test_alembic_upgrade_downgrade_on_disposable_sqlite(tmp_path):
    db_file = tmp_path / "disposable.db"
    db_url = f"sqlite:///{db_file}"
    cfg = _make_alembic_cfg(db_url)

    command.upgrade(cfg, "head")
    engine = build_engine(db_url)
    tables_after_upgrade = set(inspect(engine).get_table_names())
    assert EXPECTED_TABLES.issubset(tables_after_upgrade)
    engine.dispose()

    command.downgrade(cfg, "base")
    engine = build_engine(db_url)
    tables_after_downgrade = set(inspect(engine).get_table_names())
    assert "clinics" not in tables_after_downgrade
    assert "patients" not in tables_after_downgrade
    assert "report_shares" not in tables_after_downgrade
    engine.dispose()

    # Re-upgrade cleanly
    command.upgrade(cfg, "head")
    engine = build_engine(db_url)
    assert EXPECTED_TABLES.issubset(set(inspect(engine).get_table_names()))
    engine.dispose()


def test_alembic_preserves_existing_sqlite_records(tmp_path):
    db_file = tmp_path / "existing_data.db"
    init_db(str(db_file))

    now_utc = datetime.now(timezone.utc).isoformat()
    conn = sqlite3.connect(str(db_file))
    try:
        with conn:
            conn.execute(
                "INSERT INTO doctors (id, email, full_name, specialty, password_hash, created_at_utc) VALUES (?, ?, ?, ?, ?, ?)",
                ("doc-1", "existing@clinic.test", "Dr. Existing", "Cardiology", "hash", now_utc),
            )
            conn.execute(
                "INSERT INTO audit_events (event_type, actor_doctor_id, report_id, detail, created_at_utc) VALUES (?, ?, ?, ?, ?)",
                ("REGISTER", "doc-1", None, "Pre-migration row", now_utc),
            )
    finally:
        conn.close()

    db_url = f"sqlite:///{db_file}"
    cfg = _make_alembic_cfg(db_url)
    command.upgrade(cfg, "head")

    conn = sqlite3.connect(str(db_file))
    try:
        doc_row = conn.execute("SELECT email, full_name FROM doctors WHERE id = 'doc-1'").fetchone()
        audit_row = conn.execute("SELECT event_type, detail FROM audit_events WHERE actor_doctor_id = 'doc-1'").fetchone()
        assert doc_row == ("existing@clinic.test", "Dr. Existing")
        assert audit_row == ("REGISTER", "Pre-migration row")
    finally:
        conn.close()


def test_postgresql_dialect_ddl_compatibility():
    pg_dialect = postgresql.dialect()
    for table_name, table in Base.metadata.tables.items():
        ddl = str(CreateTable(table).compile(dialect=pg_dialect))
        assert f"CREATE TABLE {table_name}" in ddl
