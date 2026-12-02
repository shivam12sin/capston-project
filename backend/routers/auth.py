"""Doctor authentication, CSRF, profile, and directory routes."""

import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from backend.config import COOKIE_SAMESITE, COOKIE_SECURE, CSRF_COOKIE_NAME, SESSION_COOKIE_NAME, SESSION_TTL_HOURS
from backend.database import get_connection, init_db, write_audit_event
from backend.schemas import (
    AuthResponse,
    DoctorDirectoryEntry,
    DoctorLoginRequest,
    DoctorProfile,
    DoctorProfileUpdateRequest,
    DoctorRegisterRequest,
)
from backend.security.authentication import (
    clear_auth_cookies,
    create_session_token,
    generate_csrf_token,
    hash_password_argon2,
    hash_token,
    session_expiry_iso,
    set_auth_cookies,
    validate_password_strength,
    verify_password_with_rehash,
)
from backend.security.authorization import get_current_doctor
from backend.security.rate_limit import auth_rate_limiter, client_rate_key

router = APIRouter()


def _doctor_profile_from_row(row: Any) -> DoctorProfile:
    return DoctorProfile(
        id=row["id"],
        email=row["email"],
        full_name=row["full_name"],
        specialty=row["specialty"],
        email_verified=False,
        created_at_utc=row["created_at_utc"],
    )


@router.get("/auth/csrf", tags=["Auth"])
def get_csrf_token(request: Request, response: Response):
    """Issue a signed, session-bound CSRF token cookie."""
    session_cookie = request.cookies.get(SESSION_COOKIE_NAME)
    session_hash = hash_token(session_cookie.strip()) if session_cookie else None
    token = generate_csrf_token(session_hash)
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=token,
        max_age=int(SESSION_TTL_HOURS * 3600),
        httponly=False,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,
        path="/",
    )
    return {"csrf_token": token}


@router.post("/auth/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED, tags=["Auth"])
def register_doctor(request_body: DoctorRegisterRequest, request: Request, response: Response):
    """Register a new doctor account with Argon2id password hashing and HttpOnly session cookie."""
    auth_rate_limiter.check(client_rate_key(request, "register"))
    init_db()

    email_norm = request_body.email.strip().lower()
    if "@" not in email_norm or "." not in email_norm.split("@")[-1]:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Valid email address is required.")

    if request_body.confirm_password is not None and request_body.password != request_body.confirm_password:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Passwords do not match.")

    validate_password_strength(request_body.password)

    doctor_id = str(uuid.uuid4())
    now_utc = datetime.now(timezone.utc).isoformat()
    pw_hash = hash_password_argon2(request_body.password)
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
                        request_body.full_name.strip(),
                        request_body.specialty.strip(),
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
                    detail="Doctor account registered",
                )
        except sqlite3.IntegrityError:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email address already exists.",
            )

    csrf_token = set_auth_cookies(response, raw_token, session_token_hash=token_digest)
    return AuthResponse(
        token=raw_token,
        expires_at_utc=expires_at,
        csrf_token=csrf_token,
        doctor=DoctorProfile(
            id=doctor_id,
            email=email_norm,
            full_name=request_body.full_name.strip(),
            specialty=request_body.specialty.strip(),
            email_verified=False,
            created_at_utc=now_utc,
        ),
    )


@router.post("/auth/login", response_model=AuthResponse, tags=["Auth"])
def login_doctor(request_body: DoctorLoginRequest, request: Request, response: Response):
    """
    Authenticate a doctor, upgrade legacy PBKDF2 hashes to Argon2id on success,
    rotate any prior session cookie, and issue an HttpOnly session cookie.
    """
    auth_rate_limiter.check(client_rate_key(request, "login"))
    init_db()
    email_norm = request_body.email.strip().lower()
    now_utc = datetime.now(timezone.utc).isoformat()

    with get_connection() as conn:
        row = conn.execute(
            "SELECT id, email, full_name, specialty, password_hash, created_at_utc FROM doctors WHERE email = ?",
            (email_norm,),
        ).fetchone()

        is_valid = False
        needs_rehash = False
        if row is not None:
            is_valid, needs_rehash = verify_password_with_rehash(
                request_body.password, row["password_hash"]
            )

        if not is_valid:
            auth_rate_limiter.check(client_rate_key(request, "login_failure"))
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password.",
            )

        raw_token, token_digest = create_session_token()
        expires_at = session_expiry_iso()
        prior_cookie = request.cookies.get(SESSION_COOKIE_NAME)

        with conn:
            if needs_rehash:
                upgraded_hash = hash_password_argon2(request_body.password)
                conn.execute(
                    "UPDATE doctors SET password_hash = ? WHERE id = ?",
                    (upgraded_hash, row["id"]),
                )
            if prior_cookie:
                conn.execute(
                    "UPDATE sessions SET revoked = 1 WHERE token_hash = ?",
                    (hash_token(prior_cookie),),
                )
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

    csrf_token = set_auth_cookies(response, raw_token, session_token_hash=token_digest)
    return AuthResponse(
        token=raw_token,
        expires_at_utc=expires_at,
        csrf_token=csrf_token,
        doctor=_doctor_profile_from_row(row),
    )


@router.post("/auth/logout", tags=["Auth"])
def logout_doctor(
    response: Response,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
):
    """Revoke the active server-side session and expire authentication cookies."""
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
    clear_auth_cookies(response)
    return {"status": "logged_out"}


@router.get("/auth/me", response_model=DoctorProfile, tags=["Auth"])
def get_authenticated_doctor(current_doctor: Dict[str, Any] = Depends(get_current_doctor)):
    """Return the currently authenticated doctor's safe profile."""
    return DoctorProfile(
        id=current_doctor["id"],
        email=current_doctor["email"],
        full_name=current_doctor["full_name"],
        specialty=current_doctor["specialty"],
        email_verified=False,
        created_at_utc=current_doctor["created_at_utc"],
    )


@router.patch("/auth/me", response_model=DoctorProfile, tags=["Auth"])
def update_authenticated_doctor_profile(
    request_body: DoctorProfileUpdateRequest,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
):
    """Update permitted profile fields (full_name, specialty) for the authenticated doctor."""
    init_db()
    new_name = (
        request_body.full_name.strip()
        if request_body.full_name is not None
        else current_doctor["full_name"]
    )
    new_specialty = (
        request_body.specialty.strip()
        if request_body.specialty is not None
        else current_doctor["specialty"]
    )
    if len(new_name) < 2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Full name must be at least 2 characters.",
        )

    with get_connection() as conn:
        with conn:
            conn.execute(
                "UPDATE doctors SET full_name = ?, specialty = ? WHERE id = ?",
                (new_name, new_specialty, current_doctor["id"]),
            )
            write_audit_event(
                conn,
                event_type="PROFILE_UPDATED",
                actor_doctor_id=current_doctor["id"],
                detail="Doctor updated profile metadata",
            )
        row = conn.execute(
            "SELECT id, email, full_name, specialty, created_at_utc FROM doctors WHERE id = ?",
            (current_doctor["id"],),
        ).fetchone()

    return _doctor_profile_from_row(row)


@router.get("/doctors", response_model=List[DoctorDirectoryEntry], tags=["Auth"])
def list_doctors(current_doctor: Dict[str, Any] = Depends(get_current_doctor)):
    """List minimal doctor directory fields for recipient selection (never exposes hashes/secrets)."""
    init_db()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, email, full_name, specialty FROM doctors ORDER BY full_name ASC"
        ).fetchall()
    return [
        DoctorDirectoryEntry(
            id=r["id"],
            email=r["email"],
            full_name=r["full_name"],
            specialty=r["specialty"],
        )
        for r in rows
    ]
