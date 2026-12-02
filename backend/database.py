"""
Database Foundation for ECG Intelligence.

Provides:
1. SQLAlchemy 2.x DeclarativeBase, engine factory, sessionmaker, and FastAPI `get_db` dependency
   supporting both SQLite (local development) and PostgreSQL (cloud deployment) via `DATABASE_URL`.
2. Backward-compatible `sqlite3` helpers (`get_connection`, `init_db`, `write_audit_event`)
   used by existing auth and multi-doctor sharing routes.
"""

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator, Optional

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from backend.config import DATABASE_URL, SQLITE_DB_PATH


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy 2.x ORM models."""


def get_db_path() -> str:
    """Resolve the active SQLite database path (respects dynamic env overrides in tests)."""
    return os.environ.get("SQLITE_DB_PATH", SQLITE_DB_PATH)


def get_database_url() -> str:
    """Resolve SQLAlchemy connection URL from `DATABASE_URL` or fallback to `SQLITE_DB_PATH`."""
    env_url = os.environ.get("DATABASE_URL", DATABASE_URL).strip()
    if env_url:
        if env_url.startswith("postgres://"):
            return "postgresql://" + env_url[len("postgres://") :]
        return env_url
    sqlite_path = os.path.abspath(get_db_path())
    parent_dir = os.path.dirname(sqlite_path)
    if parent_dir:
        os.makedirs(parent_dir, exist_ok=True)
    return f"sqlite:///{sqlite_path}"


def build_engine(database_url: Optional[str] = None) -> Engine:
    """Create a SQLAlchemy Engine configured for SQLite or PostgreSQL."""
    url = database_url or get_database_url()
    is_sqlite = url.startswith("sqlite")
    kwargs = (
        {"connect_args": {"check_same_thread": False, "timeout": 15.0}}
        if is_sqlite
        else {"pool_pre_ping": True}
    )
    engine = create_engine(url, future=True, **kwargs)

    if is_sqlite:

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragmas(dbapi_conn, _connection_record):
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA foreign_keys = ON;")
            cursor.execute("PRAGMA journal_mode = WAL;")
            cursor.execute("PRAGMA busy_timeout = 10000;")
            cursor.close()

    return engine


def get_session_factory(database_url: Optional[str] = None) -> sessionmaker[Session]:
    """Create a SQLAlchemy sessionmaker bound to the configured database."""
    engine = build_engine(database_url)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """FastAPI dependency yielding a scoped SQLAlchemy Session."""
    init_sqlalchemy_models()
    session_factory = get_session_factory()
    db = session_factory()
    try:
        yield db
    finally:
        db.close()


def init_sqlalchemy_models(database_url: Optional[str] = None) -> Engine:
    """Import all ORM models and ensure tables exist (for disposable test databases)."""
    import backend.models  # noqa: F401

    engine = build_engine(database_url)
    Base.metadata.create_all(bind=engine)
    return engine


@contextmanager
def get_connection(db_path: Optional[str] = None) -> Iterator[sqlite3.Connection]:
    """Yield a short-lived sqlite3 connection with foreign keys and WAL mode enabled."""
    target_path = db_path or get_db_path()
    parent_dir = os.path.dirname(os.path.abspath(target_path))
    if parent_dir:
        os.makedirs(parent_dir, exist_ok=True)

    conn = sqlite3.connect(target_path, timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA busy_timeout = 10000;")
        yield conn
    finally:
        conn.close()


def init_db(db_path: Optional[str] = None) -> None:
    """Create legacy/existing sqlite3 tables and indexes if they do not exist."""
    with get_connection(db_path) as conn:
        with conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS doctors (
                    id TEXT PRIMARY KEY,
                    email TEXT NOT NULL UNIQUE,
                    full_name TEXT NOT NULL,
                    specialty TEXT NOT NULL DEFAULT '',
                    password_hash TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'active',
                    deactivated_at_utc TEXT,
                    created_at_utc TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY,
                    doctor_id TEXT NOT NULL REFERENCES doctors(id) ON DELETE CASCADE,
                    created_at_utc TEXT NOT NULL,
                    expires_at_utc TEXT NOT NULL,
                    revoked INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS encrypted_reports (
                    report_id TEXT PRIMARY KEY,
                    record_id TEXT NOT NULL,
                    sender_doctor_id TEXT NOT NULL REFERENCES doctors(id),
                    recipient_doctor_id TEXT NOT NULL REFERENCES doctors(id),
                    schema_version TEXT NOT NULL,
                    payload_type TEXT NOT NULL,
                    target_class TEXT NOT NULL,
                    nonce_b64 TEXT NOT NULL,
                    ciphertext_b64 TEXT NOT NULL,
                    aad_b64 TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'sent',
                    sent_at_utc TEXT NOT NULL,
                    acknowledged_at_utc TEXT
                );

                CREATE TABLE IF NOT EXISTS audit_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL,
                    actor_doctor_id TEXT,
                    report_id TEXT,
                    detail TEXT,
                    created_at_utc TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_sessions_doctor
                    ON sessions(doctor_id);
                CREATE INDEX IF NOT EXISTS idx_reports_recipient
                    ON encrypted_reports(recipient_doctor_id, sent_at_utc DESC);
                CREATE INDEX IF NOT EXISTS idx_reports_sender
                    ON encrypted_reports(sender_doctor_id, sent_at_utc DESC);
                CREATE INDEX IF NOT EXISTS idx_audit_actor
                    ON audit_events(actor_doctor_id, created_at_utc DESC);
                CREATE INDEX IF NOT EXISTS idx_audit_report
                    ON audit_events(report_id);
                """
            )
            existing_doc_cols = {
                row[1] for row in conn.execute("PRAGMA table_info(doctors)").fetchall()
            }
            if "status" not in existing_doc_cols:
                conn.execute(
                    "ALTER TABLE doctors ADD COLUMN status TEXT NOT NULL DEFAULT 'active'"
                )
            if "deactivated_at_utc" not in existing_doc_cols:
                conn.execute("ALTER TABLE doctors ADD COLUMN deactivated_at_utc TEXT")


def write_audit_event(
    conn: sqlite3.Connection,
    event_type: str,
    actor_doctor_id: Optional[str] = None,
    report_id: Optional[str] = None,
    detail: Optional[str] = None,
) -> None:
    """Insert an audit log row without storing secrets or decrypted medical content."""
    conn.execute(
        """
        INSERT INTO audit_events (event_type, actor_doctor_id, report_id, detail, created_at_utc)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            event_type,
            actor_doctor_id,
            report_id,
            detail,
            datetime.now(timezone.utc).isoformat(),
        ),
    )
