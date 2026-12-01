"""
Authentication & Session Management for Multi-Doctor Sharing.

Uses Python standard library primitives:
- PBKDF2-HMAC-SHA256 with 600,000 iterations and 16-byte random salt.
- Cryptographically random opaque bearer tokens (only SHA-256 hashes stored in SQLite).
"""

import base64
import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple

from fastapi import Header, HTTPException, status

from backend.config import SESSION_TTL_HOURS
from backend.database import get_connection, init_db

PBKDF2_ITERATIONS = 600_000


def hash_password(password: str) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 (>= 600,000 iterations) and a random 16-byte salt."""
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    salt_b64 = base64.b64encode(salt).decode("ascii")
    digest_b64 = base64.b64encode(digest).decode("ascii")
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt_b64}${digest_b64}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password against a stored PBKDF2-HMAC-SHA256 hash in constant time."""
    try:
        algo, iter_str, salt_b64, digest_b64 = stored_hash.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        salt = base64.b64decode(salt_b64)
        expected_digest = base64.b64decode(digest_b64)
    except Exception:
        return False

    computed = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(computed, expected_digest)


def hash_token(token: str) -> str:
    """Return the SHA-256 hex digest of an opaque bearer token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session_token() -> Tuple[str, str]:
    """Generate an opaque random bearer token and its SHA-256 hash."""
    raw_token = secrets.token_urlsafe(32)
    return raw_token, hash_token(raw_token)


def session_expiry_iso(ttl_hours: Optional[float] = None) -> str:
    """Return ISO-8601 UTC expiration timestamp for a new session."""
    hours = ttl_hours if ttl_hours is not None else SESSION_TTL_HOURS
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat()


def _extract_bearer_token(authorization: Optional[str]) -> str:
    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Provide a Bearer token.",
        )
    parts = authorization.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Authorization header format. Expected 'Bearer <token>'.",
        )
    return parts[1].strip()


def get_current_doctor(authorization: Optional[str] = Header(None)) -> Dict[str, Any]:
    """FastAPI dependency that validates the bearer token and returns the authenticated doctor."""
    raw_token = _extract_bearer_token(authorization)
    token_digest = hash_token(raw_token)

    init_db()
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT d.id, d.email, d.full_name, d.specialty, d.created_at_utc,
                   s.expires_at_utc, s.revoked
            FROM sessions s
            JOIN doctors d ON d.id = s.doctor_id
            WHERE s.token_hash = ?
            """,
            (token_digest,),
        ).fetchone()

    if row is None or row["revoked"]:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or revoked session token.",
        )

    expires_at = datetime.fromisoformat(row["expires_at_utc"])
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) >= expires_at:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired. Please log in again.",
        )

    return {
        "id": row["id"],
        "email": row["email"],
        "full_name": row["full_name"],
        "specialty": row["specialty"],
        "created_at_utc": row["created_at_utc"],
        "_token_hash": token_digest,
    }
