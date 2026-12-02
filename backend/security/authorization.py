"""
Authentication & Authorization Dependencies.

Supports:
- HttpOnly cookie sessions (`ecg_session`) with mandatory CSRF validation on state-changing requests.
- Explicit `Authorization: Bearer <token>` headers for non-browser/API test clients.
- Clinic membership, role-based permissions, and patient access guards (Phase 3).
"""

from datetime import datetime, timezone
from typing import Any, Dict, Iterable, Optional, Tuple

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import SESSION_COOKIE_NAME
from backend.database import get_connection, init_db
from backend.models.audit import AuditEvent
from backend.models.clinic import ClinicMembership
from backend.models.patient import Patient
from backend.security.authentication import hash_token, verify_csrf

CLINIC_ROLE_OWNER = "OWNER"
CLINIC_ROLE_ADMIN = "ADMIN"
CLINIC_ROLE_DOCTOR = "DOCTOR"
VALID_CLINIC_ROLES = {CLINIC_ROLE_OWNER, CLINIC_ROLE_ADMIN, CLINIC_ROLE_DOCTOR}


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
            SELECT d.id, d.email, d.full_name, d.specialty, d.status, d.created_at_utc,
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

    if row["status"] != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Doctor account is inactive.",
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


def _record_access_denied(db: Session, doctor_id: str, detail: str) -> None:
    db.add(
        AuditEvent(
            event_type="ACCESS_DENIED",
            actor_doctor_id=doctor_id,
            detail=detail,
            created_at_utc=datetime.now(timezone.utc).isoformat(),
        )
    )
    db.commit()


def require_clinic_membership(
    clinic_id: str,
    doctor_id: str,
    db: Optional[Session] = None,
    allowed_roles: Optional[Iterable[str]] = None,
) -> Optional[ClinicMembership]:
    """Enforce active clinic membership and optional role permissions."""
    if db is None:
        init_db()
        with get_connection() as conn:
            row = conn.execute(
                """
                SELECT id, role FROM clinic_memberships
                WHERE clinic_id = ? AND doctor_id = ? AND status = 'active'
                """,
                (clinic_id, doctor_id),
            ).fetchone()
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: active clinic membership required.",
            )
        if allowed_roles is not None and row["role"] not in set(allowed_roles):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: insufficient clinic role permissions.",
            )
        return None

    membership = db.execute(
        select(ClinicMembership).where(
            ClinicMembership.clinic_id == clinic_id,
            ClinicMembership.doctor_id == doctor_id,
            ClinicMembership.status == "active",
        )
    ).scalar_one_or_none()

    if membership is None:
        _record_access_denied(db, doctor_id, f"Non-member access attempt on clinic {clinic_id}")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: active clinic membership required.",
        )

    if allowed_roles is not None and membership.role not in set(allowed_roles):
        _record_access_denied(
            db,
            doctor_id,
            f"Role '{membership.role}' denied on clinic {clinic_id} (requires {sorted(set(allowed_roles))})",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: insufficient clinic role permissions.",
        )

    return membership


def require_patient_access(
    patient_id: str,
    doctor_id: str,
    db: Session,
    allowed_roles: Optional[Iterable[str]] = None,
) -> Tuple[Patient, ClinicMembership]:
    """Verify patient exists and caller is an active member of the patient's clinic."""
    patient = db.execute(select(Patient).where(Patient.id == patient_id)).scalar_one_or_none()
    if patient is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found.")

    membership = require_clinic_membership(
        clinic_id=patient.clinic_id,
        doctor_id=doctor_id,
        db=db,
        allowed_roles=allowed_roles,
    )
    assert membership is not None
    return patient, membership


def require_resource_permission(allowed: bool, detail: str = "Access denied.") -> None:
    """Reusable authorization check preventing insecure direct object references."""
    if not allowed:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)
