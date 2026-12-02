"""
Authentication & Authorization Dependencies.

Supports:
- HttpOnly cookie sessions (`ecg_session`) with mandatory CSRF validation on state-changing requests.
- Explicit `Authorization: Bearer <token>` headers for non-browser/API test clients.
- Reusable clinic & resource authorization guards for Phase 3+.
"""

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import Depends, Header, HTTPException, Request, status

from backend.config import SESSION_COOKIE_NAME
from backend.database import get_connection, init_db
from backend.security.authentication import hash_token, verify_csrf


def _resolve_session_token(
    request: Request,
    authorization: Optional[str],
) -> tuple[str, bool]:
    """Return (raw_token, used_cookie). Explicit Bearer header takes precedence over cookies."""
    if authorization:
        parts = authorization.split(" ", 1)
        if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid Authorization header format. Expected 'Bearer <token>'.",
            )
        return parts[1].strip(), False

    cookie_token = request.cookies.get(SESSION_COOKIE_NAME)
    if cookie_token:
        return cookie_token.strip(), True

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required.",
    )


def get_current_doctor(
    request: Request,
    authorization: Optional[str] = Header(None),
) -> Dict[str, Any]:
    """Validate session (HttpOnly cookie + CSRF, or Bearer token) and return authenticated doctor."""
    raw_token, used_cookie = _resolve_session_token(request, authorization)
    token_digest = hash_token(raw_token)
    if used_cookie:
        verify_csrf(request, session_token_hash=token_digest)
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
        "_used_cookie": used_cookie,
    }


def require_authenticated_doctor(
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
) -> Dict[str, Any]:
    """Explicit alias dependency enforcing an authenticated doctor session."""
    return current_doctor


def require_clinic_membership(clinic_id: str, doctor_id: str) -> None:
    """Foundation guard for Phase 3 clinic-scoped authorization."""
    init_db()
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT id FROM clinic_memberships
            WHERE clinic_id = ? AND doctor_id = ? AND status = 'active'
            """,
            (clinic_id, doctor_id),
        ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: active clinic membership required.",
        )


def require_resource_permission(allowed: bool, detail: str = "Access denied.") -> None:
    """Reusable authorization check preventing insecure direct object references."""
    if not allowed:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)
