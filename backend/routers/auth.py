"""Doctor authentication and directory routes."""

import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException, status

from backend.auth import (
    create_session_token,
    get_current_doctor,
    hash_password,
    session_expiry_iso,
    verify_password,
)
from backend.database import get_connection, init_db, write_audit_event
from backend.schemas import AuthResponse, DoctorLoginRequest, DoctorProfile, DoctorRegisterRequest

router = APIRouter()


def _doctor_profile_from_row(row: Any) -> DoctorProfile:
    return DoctorProfile(
        id=row["id"],
        email=row["email"],
        full_name=row["full_name"],
        specialty=row["specialty"],
        created_at_utc=row["created_at_utc"],
    )


@router.post("/auth/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED, tags=["Auth"])
def register_doctor(request: DoctorRegisterRequest):
    """Register a new doctor account with salted PBKDF2-HMAC-SHA256 password hashing."""
    init_db()
    email_norm = request.email.strip().lower()
    if "@" not in email_norm:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Valid email address is required.")

    doctor_id = str(uuid.uuid4())
    now_utc = datetime.now(timezone.utc).isoformat()
    pw_hash = hash_password(request.password)
    raw_token, token_digest = create_session_token()
    expires_at = session_expiry_iso()

    with get_connection() as conn:
        try:
            with conn:
                conn.execute(
                    """
                    INSERT INTO doctors (id, email, full_name, specialty, password_hash, created_at_utc)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        doctor_id,
                        email_norm,
                        request.full_name.strip(),
                        request.specialty.strip(),
                        pw_hash,
                        now_utc,
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO sessions (token_hash, doctor_id, created_at_utc, expires_at_utc, revoked)
                    VALUES (?, ?, ?, ?, 0)
                    """,
                    (token_digest, doctor_id, now_utc, expires_at),
                )
                write_audit_event(
                    conn,
                    event_type="REGISTER",
                    actor_doctor_id=doctor_id,
                    detail=f"Doctor registered ({email_norm})",
                )
        except sqlite3.IntegrityError:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email address already exists.",
            )

    return AuthResponse(
        token=raw_token,
        expires_at_utc=expires_at,
        doctor=DoctorProfile(
            id=doctor_id,
            email=email_norm,
            full_name=request.full_name.strip(),
            specialty=request.specialty.strip(),
            created_at_utc=now_utc,
        ),
    )


@router.post("/auth/login", response_model=AuthResponse, tags=["Auth"])
def login_doctor(request: DoctorLoginRequest):
    """Authenticate a doctor and issue an opaque bearer session token."""
    init_db()
    email_norm = request.email.strip().lower()
    now_utc = datetime.now(timezone.utc).isoformat()

    with get_connection() as conn:
        row = conn.execute(
            "SELECT id, email, full_name, specialty, password_hash, created_at_utc FROM doctors WHERE email = ?",
            (email_norm,),
        ).fetchone()

        if row is None or not verify_password(request.password, row["password_hash"]):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password.",
            )

        raw_token, token_digest = create_session_token()
        expires_at = session_expiry_iso()
        with conn:
            conn.execute(
                """
                INSERT INTO sessions (token_hash, doctor_id, created_at_utc, expires_at_utc, revoked)
                VALUES (?, ?, ?, ?, 0)
                """,
                (token_digest, row["id"], now_utc, expires_at),
            )
            write_audit_event(
                conn,
                event_type="LOGIN",
                actor_doctor_id=row["id"],
                detail="Doctor session started",
            )

    return AuthResponse(
        token=raw_token,
        expires_at_utc=expires_at,
        doctor=_doctor_profile_from_row(row),
    )


@router.post("/auth/logout", tags=["Auth"])
def logout_doctor(current_doctor: Dict[str, Any] = Depends(get_current_doctor)):
    """Revoke the active bearer session token."""
    init_db()
    with get_connection() as conn:
        with conn:
            conn.execute(
                "UPDATE sessions SET revoked = 1 WHERE token_hash = ?",
                (current_doctor["_token_hash"],),
            )
            write_audit_event(
                conn,
                event_type="LOGOUT",
                actor_doctor_id=current_doctor["id"],
                detail="Doctor session revoked",
            )
    return {"status": "logged_out"}


@router.get("/auth/me", response_model=DoctorProfile, tags=["Auth"])
def get_authenticated_doctor(current_doctor: Dict[str, Any] = Depends(get_current_doctor)):
    """Return the currently authenticated doctor's profile."""
    return DoctorProfile(
        id=current_doctor["id"],
        email=current_doctor["email"],
        full_name=current_doctor["full_name"],
        specialty=current_doctor["specialty"],
        created_at_utc=current_doctor["created_at_utc"],
    )


@router.get("/doctors", response_model=List[DoctorProfile], tags=["Auth"])
def list_doctors(current_doctor: Dict[str, Any] = Depends(get_current_doctor)):
    """List registered doctors for recipient selection (never returns password or token hashes)."""
    init_db()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, email, full_name, specialty, created_at_utc FROM doctors ORDER BY full_name ASC"
        ).fetchall()
    return [_doctor_profile_from_row(r) for r in rows]
