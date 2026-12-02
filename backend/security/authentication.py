"""
Authentication, Password Hashing (Argon2id + PBKDF2 migration),
Session-Bound Signed CSRF, and Cookie utilities.
"""

import base64
import hashlib
import hmac
import os
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple
from urllib.parse import urlparse

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import HTTPException, Request, Response, status

from backend.config import (
    COOKIE_SAMESITE,
    COOKIE_SECURE,
    CORS_ORIGINS,
    CSRF_COOKIE_NAME,
    CSRF_HEADER_NAME,
    CSRF_SECRET,
    SESSION_COOKIE_NAME,
    SESSION_TTL_HOURS,
)

PBKDF2_ITERATIONS = 600_000
_EPHEMERAL_CSRF_SECRET = secrets.token_bytes(32)

_ARGON2_HASHER = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=2,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)


def _get_csrf_secret_bytes() -> bytes:
    env_secret = os.environ.get("CSRF_SECRET", CSRF_SECRET).strip()
    if env_secret:
        return hashlib.sha256(env_secret.encode("utf-8")).digest()
    return _EPHEMERAL_CSRF_SECRET


def validate_password_strength(password: str) -> None:
    """Enforce reasonable password complexity without exposing secrets."""
    if len(password) < 8:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must be at least 8 characters long.",
        )
    has_letter = any(ch.isalpha() for ch in password)
    has_digit = any(ch.isdigit() for ch in password)
    if not (has_letter and has_digit):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must include at least one letter and one number.",
        )


def hash_password_argon2(password: str) -> str:
    """Hash a password using Argon2id with a unique random salt."""
    return _ARGON2_HASHER.hash(password)


def hash_password_pbkdf2(password: str) -> str:
    """Legacy PBKDF2-HMAC-SHA256 password hashing (retained for backward-compatible tests)."""
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    salt_b64 = base64.b64encode(salt).decode("ascii")
    digest_b64 = base64.b64encode(digest).decode("ascii")
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt_b64}${digest_b64}"


def _verify_pbkdf2(password: str, stored_hash: str) -> bool:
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


def verify_password_with_rehash(password: str, stored_hash: str) -> Tuple[bool, bool]:
    """
    Verify password against Argon2id or legacy PBKDF2-HMAC-SHA256 hashes.

    Returns:
        (is_valid, needs_rehash_to_argon2id)
    """
    if not stored_hash or not isinstance(stored_hash, str):
        return False, False

    if stored_hash.startswith("$argon2id$"):
        try:
            _ARGON2_HASHER.verify(stored_hash, password)
            return True, _ARGON2_HASHER.check_needs_rehash(stored_hash)
        except (VerifyMismatchError, InvalidHashError, Exception):
            return False, False

    if stored_hash.startswith("pbkdf2_sha256$"):
        is_valid = _verify_pbkdf2(password, stored_hash)
        return is_valid, is_valid

    return False, False


def hash_token(token: str) -> str:
    """Return the SHA-256 hex digest of an opaque session token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session_token() -> Tuple[str, str]:
    """Generate an opaque cryptographically random token and its SHA-256 hash."""
    raw_token = secrets.token_urlsafe(32)
    return raw_token, hash_token(raw_token)


def generate_csrf_token(session_token_hash: Optional[str] = None) -> str:
    """Generate an HMAC-SHA256 signed, expirable, session-bound CSRF token."""
    binding = session_token_hash[:16] if session_token_hash else "anon"
    issued_at = str(int(time.time()))
    nonce = secrets.token_hex(12)
    payload = f"{binding}.{issued_at}.{nonce}"
    sig = hmac.new(_get_csrf_secret_bytes(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def session_expiry_iso(ttl_hours: Optional[float] = None) -> str:
    """Return ISO-8601 UTC expiration timestamp for a new session."""
    hours = ttl_hours if ttl_hours is not None else SESSION_TTL_HOURS
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat()


def set_auth_cookies(
    response: Response,
    session_token: str,
    session_token_hash: Optional[str] = None,
) -> str:
    """Attach HttpOnly session cookie and signed session-bound CSRF cookie to a response."""
    max_age = int(SESSION_TTL_HOURS * 3600)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=session_token,
        max_age=max_age,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,
        path="/",
    )
    active_csrf = generate_csrf_token(session_token_hash or hash_token(session_token))
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=active_csrf,
        max_age=max_age,
        httponly=False,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,
        path="/",
    )
    return active_csrf


def clear_auth_cookies(response: Response) -> None:
    """Expire both session and CSRF cookies on logout."""
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,
    )
    response.delete_cookie(
        key=CSRF_COOKIE_NAME,
        path="/",
        httponly=False,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,
    )


def _validate_origin_or_referer(request: Request) -> None:
    """Validate Origin or Referer against configured CORS_ORIGINS / Host when present."""
    origin = request.headers.get("Origin")
    referer = request.headers.get("Referer")
    candidate = origin or referer
    if not candidate:
        return

    parsed = urlparse(candidate)
    if not parsed.scheme or not parsed.netloc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid request Origin/Referer header.",
        )
    candidate_origin = f"{parsed.scheme}://{parsed.netloc}".lower()

    allowed = {o.lower() for o in CORS_ORIGINS if o != "*"}
    host_header = request.headers.get("Host")
    if host_header:
        allowed.add(f"{request.url.scheme}://{host_header}".lower())

    if candidate_origin not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cross-origin state-changing request rejected.",
        )


def verify_csrf(request: Request, session_token_hash: Optional[str] = None) -> None:
    """
    Enforce Origin/Referer + server-side HMAC-signed, expirable, session-bound CSRF validation
    for cookie-authenticated state-changing requests.
    """
    if request.method.upper() in {"GET", "HEAD", "OPTIONS"}:
        return

    _validate_origin_or_referer(request)

    cookie_csrf = request.cookies.get(CSRF_COOKIE_NAME)
    header_csrf = request.headers.get(CSRF_HEADER_NAME)

    if not cookie_csrf or not header_csrf:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Missing CSRF token.",
        )

    if not hmac.compare_digest(cookie_csrf, header_csrf):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid CSRF token.",
        )

    parts = header_csrf.split(".")
    if len(parts) != 4:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Malformed CSRF token.",
        )

    binding, issued_at_str, nonce, sig = parts
    payload = f"{binding}.{issued_at_str}.{nonce}"
    expected_sig = hmac.new(
        _get_csrf_secret_bytes(), payload.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid CSRF signature.",
        )

    expected_binding = session_token_hash[:16] if session_token_hash else "anon"
    if not hmac.compare_digest(binding, expected_binding):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF token does not match active session.",
        )

    try:
        issued_at = int(issued_at_str)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid CSRF timestamp.",
        )

    max_age = int(SESSION_TTL_HOURS * 3600)
    now_ts = int(time.time())
    if now_ts - issued_at > max_age or issued_at - now_ts > 60:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Expired CSRF token.",
        )
