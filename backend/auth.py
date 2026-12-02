"""
Backward-compatible Authentication Facade.

Delegates session resolution to `backend.security.authorization.get_current_doctor`
and preserves `hash_password` (PBKDF2) / `verify_password` (PBKDF2 + Argon2id)
for existing Phase 1 / multi-doctor tests.
"""

from backend.security.authentication import (
    create_session_token,
    hash_password_pbkdf2 as hash_password,
    hash_token,
    session_expiry_iso,
    verify_password_with_rehash,
)
from backend.security.authorization import get_current_doctor


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password against PBKDF2-HMAC-SHA256 or Argon2id hashes."""
    ok, _ = verify_password_with_rehash(password, stored_hash)
    return ok


__all__ = [
    "create_session_token",
    "get_current_doctor",
    "hash_password",
    "hash_token",
    "session_expiry_iso",
    "verify_password",
]
