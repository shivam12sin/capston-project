"""
SQLite Persistence Layer for Multi-Doctor Encrypted Report Sharing.

Tables:
- doctors: registered doctor profiles and salted PBKDF2 password hashes
- sessions: SHA-256 hashes of opaque bearer tokens with expiration and revocation
- encrypted_reports: AES-256-GCM encrypted report envelopes (no plaintext medical content)
- audit_events: security and sharing audit trail (no secrets or decrypted payloads)
"""

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator, Optional

from backend.config import SQLITE_DB_PATH


def get_db_path() -> str:
    """Resolve the active SQLite database path (respects dynamic env overrides in tests)."""
    return os.environ.get("SQLITE_DB_PATH", SQLITE_DB_PATH)


@contextmanager
def get_connection(db_path: Optional[str] = None) -> Iterator[sqlite3.Connection]:
    """Yield a short-lived SQLite connection with foreign keys and WAL mode enabled."""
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
    """Create database tables and indexes if they do not exist."""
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
