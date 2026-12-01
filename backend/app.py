"""
FastAPI Backend Application for End-to-End ECG Deep Learning Analysis.

Features:
- 12-lead ECG inference with calibrated probabilities
- Class-specific temporal Grad-CAM explanations
- AES-256-GCM authenticated report encryption and tamper detection
- Demo record loading for prototype testing
"""

import os
import time
import json
import uuid
import base64
import sqlite3
from datetime import datetime, timezone
from typing import List, Dict, Any

from fastapi import FastAPI, HTTPException, Depends, status
from fastapi.middleware.cors import CORSMiddleware

from backend.config import (
    MODEL_NAME,
    TEMPERATURE,
    DECISION_THRESHOLD,
    TARGET_LABELS,
    LEAD_NAMES,
    SAMPLING_RATE_HZ,
    EXPECTED_SIGNAL_LENGTH,
    CORS_ORIGINS,
    CHECKPOINT_PATH,
)
from backend.schemas import (
    HealthResponse,
    MetadataResponse,
    PredictRequest,
    PredictResponse,
    ExplainRequest,
    ExplainResponse,
    EncryptReportRequest,
    EncryptReportResponse,
    DecryptReportRequest,
    DecryptReportResponse,
    IngestEnvelopeRequest,
    IngestReceiptResponse,
    DemoRecord,
    DoctorRegisterRequest,
    DoctorLoginRequest,
    DoctorProfile,
    AuthResponse,
    ShareReportRequest,
    SharedReportSummary,
    SharedReportDecryptResponse,
    AcknowledgeReportResponse,
    AuditEventResponse,
)
from backend.database import get_connection, init_db, write_audit_event
from backend.auth import (
    hash_password,
    verify_password,
    create_session_token,
    session_expiry_iso,
    get_current_doctor,
)
from backend.model_service import ModelService
from ml.security.encryption import (
    encrypt_report,
    decrypt_report,
    generate_key_b64,
    load_key_from_env,
    AuthenticationError,
    KeyConfigError,
    EncryptionError,
)
from ml.security.replay_protection import global_replay_cache, ReplayValidationError
from ml.security.report_schema import (
    validate_semantic_consistency,
    generate_report_aad,
    ExplainableECGReport,
)

# Initialize FastAPI App
app = FastAPI(
    title="ECG Capstone Deep Learning API",
    description="End-to-end 12-lead ECG analysis prototype with calibrated multi-label prediction, Grad-CAM attribution, and AES-256-GCM secure reports.",
    version="1.0.0",
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize Model Service
model_service = ModelService(checkpoint_path=CHECKPOINT_PATH)


@app.get("/health", response_model=HealthResponse, tags=["System"])
def get_health():
    """Service health and model load state (never leaks secrets)."""
    return HealthResponse(
        status="ok",
        model_loaded=model_service.model_loaded,
        model_name=MODEL_NAME,
        device=str(model_service.device),
        checkpoint_path=os.path.basename(CHECKPOINT_PATH),
    )


@app.get("/metadata", response_model=MetadataResponse, tags=["System"])
def get_metadata():
    """Task metadata, label configuration, and research disclaimer."""
    return MetadataResponse(
        target_labels=TARGET_LABELS,
        lead_names=LEAD_NAMES,
        sampling_rate_hz=SAMPLING_RATE_HZ,
        signal_length_samples=EXPECTED_SIGNAL_LENGTH,
        model_name=MODEL_NAME,
        temperature=TEMPERATURE,
        decision_threshold=DECISION_THRESHOLD,
        disclaimer="Research and educational prototype only. Not for clinical diagnostic use or patient care decisions.",
    )


@app.post("/predict", response_model=PredictResponse, tags=["Inference"])
def predict(request: PredictRequest):
    """
    Run multi-label inference on a 12-lead ECG signal or supported record ID.
    
    Accepts 12-lead waveform array or supported record_id. Returns raw and calibrated probabilities.
    """
    try:
        raw_probs, cal_probs, preds, latency, resolved_id = model_service.predict(
            raw_signal=request.signal,
            record_id=request.record_id,
            apply_calibration=request.apply_calibration,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Inference error: {str(e)}",
        )

    return PredictResponse(
        record_id=resolved_id,
        raw_probabilities=raw_probs,
        calibrated_probabilities=cal_probs,
        predictions=preds,
        decision_threshold=model_service.threshold,
        latency_ms=round(latency, 2),
        timestamp_utc=datetime.now(timezone.utc).isoformat(),
        model_name=MODEL_NAME,
        disclaimer="Research and educational prototype only. Not for clinical use.",
    )


@app.post("/explain", response_model=ExplainResponse, tags=["Explainability"])
def explain(request: ExplainRequest):
    """
    Generate class-specific 1D temporal Grad-CAM heatmap.
    
    Produces 1,000 temporal activation points in [0, 1] aligned with the ECG signal.
    """
    try:
        heatmap, peak_time_s, summary, resolved_id = model_service.explain(
            raw_signal=request.signal,
            record_id=request.record_id,
            target_class=request.target_class,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Grad-CAM generation error: {str(e)}",
        )

    return ExplainResponse(
        record_id=resolved_id,
        target_class=request.target_class,
        heatmap=heatmap,
        sampling_rate_hz=SAMPLING_RATE_HZ,
        peak_activation_time_s=peak_time_s,
        top_lead_summary=summary,
        disclaimer="Temporal Grad-CAM highlights model feature activation density; it does NOT constitute clinical validation or medical diagnosis.",
    )


@app.post("/reports/encrypt", response_model=EncryptReportResponse, tags=["Security"])
def encrypt_diagnostic_report(request: EncryptReportRequest):
    """
    Encrypt a structured report payload using AES-256-GCM.
    
    Uses server-side key loaded from environment and generates a fresh 96-bit nonce.
    Secret key is never accepted in request bodies, sent to browsers, or printed in logs.
    """
    try:
        key_bytes = load_key_from_env()
    except KeyConfigError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Server encryption key configuration error: {str(e)}",
        )

    try:
        envelope = encrypt_report(
            report_dict=request.report,
            key=key_bytes,
            aad_dict=request.aad,
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Report encryption failed: {str(e)}",
        )

    return EncryptReportResponse(**envelope)


@app.post("/reports/decrypt", response_model=DecryptReportResponse, tags=["Security"])
def decrypt_diagnostic_report(request: DecryptReportRequest):
    """
    Decrypt and verify an AES-256-GCM encrypted report envelope.
    
    Uses configured server-side key. Rejects any ciphertext tampering, nonce modification,
    or authenticated additional data (AAD) corruption with an authentication error.
    """
    try:
        key_bytes = load_key_from_env()
    except KeyConfigError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Server decryption key configuration error: {str(e)}",
        )

    envelope_dict = {
        "nonce_b64": request.nonce_b64,
        "ciphertext_b64": request.ciphertext_b64,
        "aad_b64": request.aad_b64 or "",
    }

    try:
        report = decrypt_report(encrypted_envelope=envelope_dict, key=key_bytes)
    except AuthenticationError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except EncryptionError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Decryption failure: {str(e)}",
        )

    return DecryptReportResponse(report=report)


@app.post("/reports/ingest", response_model=IngestReceiptResponse, tags=["Transmission"])
def ingest_encrypted_report(request: IngestEnvelopeRequest):
    """
    Ingest and verify an AES-256-GCM encrypted explainable ECG report envelope.
    
    Performs:
    1. Envelope length and structural validation.
    2. Replay protection and freshness validation.
    3. Server-managed key retrieval and cryptographic AEAD authentication.
    4. Semantic cross-validation between authenticated AAD and decrypted payload.
    5. Full explainable report schema validation.
    6. Minimal safe receipt generation (never returns plaintext payload or secret keys).
    """
    t_start = time.perf_counter()
    recv_time_utc = datetime.now(timezone.utc).isoformat()

    # 1. Structural and length limit validation
    try:
        raw_nonce = base64.b64decode(request.nonce_b64)
        raw_ct = base64.b64decode(request.ciphertext_b64)
        raw_aad = base64.b64decode(request.aad_b64)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Malformed Base64 in envelope: {str(e)}",
        )

    if len(raw_nonce) != 12:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid nonce length: expected 12 bytes (96 bits), got {len(raw_nonce)} bytes.",
        )

    if len(raw_ct) < 16:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Ciphertext too short: must contain at least 16-byte authentication tag.",
        )

    if len(raw_ct) > 1024 * 1024:  # 1 MB limit
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Ciphertext exceeds maximum allowed payload limit (1 MB).",
        )

    # 2. Server-managed key retrieval
    try:
        key_bytes = load_key_from_env()
    except KeyConfigError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Server decryption key configuration error: {str(e)}",
        )

    # 3. Cryptographic AEAD authentication and decryption
    envelope_dict = {
        "nonce_b64": request.nonce_b64,
        "ciphertext_b64": request.ciphertext_b64,
        "aad_b64": request.aad_b64,
    }
    try:
        report_dict = decrypt_report(encrypted_envelope=envelope_dict, key=key_bytes)
    except AuthenticationError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except EncryptionError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Decryption error: {str(e)}",
        )

    # 4. Decode authenticated AAD
    try:
        aad_dict = json.loads(raw_aad.decode("utf-8"))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid AAD JSON: {str(e)}",
        )

    # 5. Freshness and replay check
    report_id = str(aad_dict.get("report_id", ""))
    msg_ts = str(aad_dict.get("timestamp_utc", ""))
    try:
        global_replay_cache.validate_and_record(report_id, msg_ts)
    except ReplayValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Replay / freshness violation: {str(e)}",
        )

    # 5. Semantic cross-validation
    try:
        validate_semantic_consistency(report_dict, aad_dict)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Semantic cross-validation failed: {str(e)}",
        )

    # 6. Schema validation
    try:
        validated_report = ExplainableECGReport(**report_dict)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Report schema validation failed: {str(e)}",
        )

    payload_type = "full_explainable" if validated_report.explanation is not None else "summary"
    t_end = time.perf_counter()
    processing_ms = (t_end - t_start) * 1000.0

    return IngestReceiptResponse(
        status="accepted",
        report_id=validated_report.report_id,
        record_id=validated_report.record_id,
        received_timestamp_utc=recv_time_utc,
        processing_time_ms=round(processing_ms, 3),
        payload_type=payload_type,
        verification={
            "cryptographic_auth": True,
            "semantic_consistency": True,
            "freshness_verified": True,
        },
    )


@app.post("/reports/ingest-plaintext", response_model=IngestReceiptResponse, tags=["Transmission"])
def ingest_plaintext_report(report_dict: Dict[str, Any]):
    """
    Ingest plaintext report directly.
    FOR CONTROLLED BENCHMARKING BASELINE ONLY.
    """
    t_start = time.perf_counter()
    recv_time_utc = datetime.now(timezone.utc).isoformat()

    try:
        validated_report = ExplainableECGReport(**report_dict)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Plaintext report schema validation failed: {str(e)}",
        )

    try:
        global_replay_cache.validate_and_record(validated_report.report_id, validated_report.timestamp_utc)
    except ReplayValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Replay / freshness violation: {str(e)}",
        )

    payload_type = "full_explainable" if validated_report.explanation is not None else "summary"
    t_end = time.perf_counter()
    processing_ms = (t_end - t_start) * 1000.0

    return IngestReceiptResponse(
        status="accepted",
        report_id=validated_report.report_id,
        record_id=validated_report.record_id,
        received_timestamp_utc=recv_time_utc,
        processing_time_ms=round(processing_ms, 3),
        payload_type=payload_type,
        verification={
            "cryptographic_auth": False,
            "semantic_consistency": True,
            "freshness_verified": True,
        },
    )


@app.get("/records/demo", response_model=List[DemoRecord], tags=["Demo"])
def get_demo_records():
    """Retrieve pre-extracted PTB-XL validation records (clearly labelled demo data)."""
    records = model_service.get_demo_records()
    return records


# ---------------------------------------------------------------------------
# Multi-Doctor Authentication & Encrypted Report Sharing
# ---------------------------------------------------------------------------

def _doctor_profile_from_row(row: Any) -> DoctorProfile:
    return DoctorProfile(
        id=row["id"],
        email=row["email"],
        full_name=row["full_name"],
        specialty=row["specialty"],
        created_at_utc=row["created_at_utc"],
    )


def _shared_summary_from_row(row: Any) -> SharedReportSummary:
    return SharedReportSummary(
        report_id=row["report_id"],
        record_id=row["record_id"],
        sender_doctor_id=row["sender_doctor_id"],
        sender_name=row["sender_name"],
        sender_email=row["sender_email"],
        recipient_doctor_id=row["recipient_doctor_id"],
        recipient_name=row["recipient_name"],
        recipient_email=row["recipient_email"],
        schema_version=row["schema_version"],
        payload_type=row["payload_type"],
        target_class=row["target_class"],
        status=row["status"],
        sent_at_utc=row["sent_at_utc"],
        acknowledged_at_utc=row["acknowledged_at_utc"],
    )


@app.post("/auth/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED, tags=["Auth"])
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


@app.post("/auth/login", response_model=AuthResponse, tags=["Auth"])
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


@app.post("/auth/logout", tags=["Auth"])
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


@app.get("/auth/me", response_model=DoctorProfile, tags=["Auth"])
def get_authenticated_doctor(current_doctor: Dict[str, Any] = Depends(get_current_doctor)):
    """Return the currently authenticated doctor's profile."""
    return DoctorProfile(
        id=current_doctor["id"],
        email=current_doctor["email"],
        full_name=current_doctor["full_name"],
        specialty=current_doctor["specialty"],
        created_at_utc=current_doctor["created_at_utc"],
    )


@app.get("/doctors", response_model=List[DoctorProfile], tags=["Auth"])
def list_doctors(current_doctor: Dict[str, Any] = Depends(get_current_doctor)):
    """List registered doctors for recipient selection (never returns password or token hashes)."""
    init_db()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, email, full_name, specialty, created_at_utc FROM doctors ORDER BY full_name ASC"
        ).fetchall()
    return [_doctor_profile_from_row(r) for r in rows]


@app.post("/sharing/send", response_model=SharedReportSummary, status_code=status.HTTP_201_CREATED, tags=["Sharing"])
def send_shared_report(
    request: ShareReportRequest,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
):
    """
    Encrypt an ExplainableECGReport v2.0.0 payload with AES-256-GCM (binding sender and
    recipient IDs into AAD), enforce freshness/replay checks, and persist only the encrypted envelope.
    """
    init_db()

    try:
        validated_report = ExplainableECGReport(**request.report)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Report schema validation failed: {str(e)}",
        )

    report_dict = validated_report.model_dump()
    report_id = validated_report.report_id
    sender_id = current_doctor["id"]
    recipient_id = request.recipient_doctor_id

    try:
        key_bytes = load_key_from_env()
    except KeyConfigError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Server encryption key configuration error: {str(e)}",
        )

    with get_connection() as conn:
        recipient_row = conn.execute(
            "SELECT id, email, full_name FROM doctors WHERE id = ?",
            (recipient_id,),
        ).fetchone()
        if recipient_row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Recipient doctor not found.",
            )

        # Freshness and in-memory replay validation
        try:
            global_replay_cache.validate_and_record(report_id, validated_report.timestamp_utc)
        except ReplayValidationError as e:
            with conn:
                write_audit_event(
                    conn,
                    event_type="TAMPER_OR_REPLAY_REJECTED",
                    actor_doctor_id=sender_id,
                    report_id=report_id,
                    detail=str(e),
                )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Replay / freshness violation: {str(e)}",
            )

        aad_dict = generate_report_aad(
            report_dict,
            sender_doctor_id=sender_id,
            recipient_doctor_id=recipient_id,
        )
        envelope = encrypt_report(report_dict=report_dict, key=key_bytes, aad_dict=aad_dict)

        payload_type = "full_explainable" if validated_report.explanation is not None else "summary"
        target_class = (
            validated_report.explanation.target_class
            if validated_report.explanation is not None
            else "NONE"
        )
        sent_at_utc = datetime.now(timezone.utc).isoformat()

        try:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute(
                    """
                    INSERT INTO encrypted_reports (
                        report_id, record_id, sender_doctor_id, recipient_doctor_id,
                        schema_version, payload_type, target_class,
                        nonce_b64, ciphertext_b64, aad_b64,
                        status, sent_at_utc, acknowledged_at_utc
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'sent', ?, NULL)
                    """,
                    (
                        report_id,
                        validated_report.record_id,
                        sender_id,
                        recipient_id,
                        validated_report.schema_version,
                        payload_type,
                        target_class,
                        envelope["nonce_b64"],
                        envelope["ciphertext_b64"],
                        envelope["aad_b64"],
                        sent_at_utc,
                    ),
                )
                write_audit_event(
                    conn,
                    event_type="REPORT_SENT",
                    actor_doctor_id=sender_id,
                    report_id=report_id,
                    detail=f"Encrypted {payload_type} report sent to recipient {recipient_id}",
                )
        except sqlite3.IntegrityError:
            with conn:
                write_audit_event(
                    conn,
                    event_type="TAMPER_OR_REPLAY_REJECTED",
                    actor_doctor_id=sender_id,
                    report_id=report_id,
                    detail="Duplicate report_id rejected by database primary key constraint",
                )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Replay / duplicate violation: report_id '{report_id}' already exists.",
            )

        row = conn.execute(
            """
            SELECT r.*,
                   s.full_name AS sender_name, s.email AS sender_email,
                   rec.full_name AS recipient_name, rec.email AS recipient_email
            FROM encrypted_reports r
            JOIN doctors s ON s.id = r.sender_doctor_id
            JOIN doctors rec ON rec.id = r.recipient_doctor_id
            WHERE r.report_id = ?
            """,
            (report_id,),
        ).fetchone()

    return _shared_summary_from_row(row)


@app.get("/sharing/inbox", response_model=List[SharedReportSummary], tags=["Sharing"])
def get_recipient_inbox(current_doctor: Dict[str, Any] = Depends(get_current_doctor)):
    """List encrypted reports addressed to the authenticated recipient doctor."""
    init_db()
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT r.*,
                   s.full_name AS sender_name, s.email AS sender_email,
                   rec.full_name AS recipient_name, rec.email AS recipient_email
            FROM encrypted_reports r
            JOIN doctors s ON s.id = r.sender_doctor_id
            JOIN doctors rec ON rec.id = r.recipient_doctor_id
            WHERE r.recipient_doctor_id = ?
            ORDER BY r.sent_at_utc DESC
            """,
            (current_doctor["id"],),
        ).fetchall()
    return [_shared_summary_from_row(r) for r in rows]


@app.get("/sharing/sent", response_model=List[SharedReportSummary], tags=["Sharing"])
def get_sent_history(current_doctor: Dict[str, Any] = Depends(get_current_doctor)):
    """List metadata and acknowledgment status of reports sent by the authenticated doctor."""
    init_db()
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT r.*,
                   s.full_name AS sender_name, s.email AS sender_email,
                   rec.full_name AS recipient_name, rec.email AS recipient_email
            FROM encrypted_reports r
            JOIN doctors s ON s.id = r.sender_doctor_id
            JOIN doctors rec ON rec.id = r.recipient_doctor_id
            WHERE r.sender_doctor_id = ?
            ORDER BY r.sent_at_utc DESC
            """,
            (current_doctor["id"],),
        ).fetchall()
    return [_shared_summary_from_row(r) for r in rows]


@app.post("/sharing/{report_id}/decrypt", response_model=SharedReportDecryptResponse, tags=["Sharing"])
def decrypt_shared_report(
    report_id: str,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
):
    """
    Verify AEAD tag + semantic AAD binding and decrypt a shared report.
    Only the intended recipient doctor is authorized to decrypt.
    """
    init_db()
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT r.*,
                   s.full_name AS sender_name, s.email AS sender_email,
                   rec.full_name AS recipient_name, rec.email AS recipient_email
            FROM encrypted_reports r
            JOIN doctors s ON s.id = r.sender_doctor_id
            JOIN doctors rec ON rec.id = r.recipient_doctor_id
            WHERE r.report_id = ?
            """,
            (report_id,),
        ).fetchone()

        if row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shared report not found.")

        if row["recipient_doctor_id"] != current_doctor["id"]:
            with conn:
                write_audit_event(
                    conn,
                    event_type="ACCESS_DENIED",
                    actor_doctor_id=current_doctor["id"],
                    report_id=report_id,
                    detail="Unauthorized decrypt attempt by non-recipient doctor",
                )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: only the intended recipient doctor may decrypt this report.",
            )

        try:
            key_bytes = load_key_from_env()
        except KeyConfigError as e:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Server decryption key configuration error: {str(e)}",
            )

        envelope_dict = {
            "nonce_b64": row["nonce_b64"],
            "ciphertext_b64": row["ciphertext_b64"],
            "aad_b64": row["aad_b64"],
        }

        try:
            report_dict = decrypt_report(encrypted_envelope=envelope_dict, key=key_bytes)
            aad_dict = json.loads(base64.b64decode(row["aad_b64"]).decode("utf-8"))
            validate_semantic_consistency(
                report_dict,
                aad_dict,
                expected_sender_id=row["sender_doctor_id"],
                expected_recipient_id=row["recipient_doctor_id"],
            )
            ExplainableECGReport(**report_dict)
        except (AuthenticationError, EncryptionError, ValueError, Exception) as e:
            with conn:
                write_audit_event(
                    conn,
                    event_type="TAMPER_OR_REPLAY_REJECTED",
                    actor_doctor_id=current_doctor["id"],
                    report_id=report_id,
                    detail=f"Integrity verification failed on decrypt: {str(e)}",
                )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Report integrity verification failed: {str(e)}",
            )

        with conn:
            write_audit_event(
                conn,
                event_type="REPORT_DECRYPTED",
                actor_doctor_id=current_doctor["id"],
                report_id=report_id,
                detail="Recipient verified AEAD tag and decrypted report",
            )

    return SharedReportDecryptResponse(
        metadata=_shared_summary_from_row(row),
        report=report_dict,
        verification={
            "cryptographic_auth": True,
            "semantic_consistency": True,
            "recipient_authorized": True,
        },
    )


@app.post("/sharing/{report_id}/acknowledge", response_model=AcknowledgeReportResponse, tags=["Sharing"])
def acknowledge_shared_report(
    report_id: str,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
):
    """Mark a shared report as acknowledged by the intended recipient doctor."""
    init_db()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT report_id, recipient_doctor_id, status, acknowledged_at_utc FROM encrypted_reports WHERE report_id = ?",
            (report_id,),
        ).fetchone()

        if row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shared report not found.")

        if row["recipient_doctor_id"] != current_doctor["id"]:
            with conn:
                write_audit_event(
                    conn,
                    event_type="ACCESS_DENIED",
                    actor_doctor_id=current_doctor["id"],
                    report_id=report_id,
                    detail="Unauthorized acknowledge attempt by non-recipient doctor",
                )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: only the intended recipient doctor may acknowledge this report.",
            )

        ack_ts = row["acknowledged_at_utc"] or datetime.now(timezone.utc).isoformat()
        with conn:
            if row["status"] != "acknowledged":
                conn.execute(
                    "UPDATE encrypted_reports SET status = 'acknowledged', acknowledged_at_utc = ? WHERE report_id = ?",
                    (ack_ts, report_id),
                )
                write_audit_event(
                    conn,
                    event_type="REPORT_ACKNOWLEDGED",
                    actor_doctor_id=current_doctor["id"],
                    report_id=report_id,
                    detail="Recipient acknowledged receipt of report",
                )

    return AcknowledgeReportResponse(
        report_id=report_id,
        status="acknowledged",
        acknowledged_at_utc=ack_ts,
    )


@app.get("/sharing/audit", response_model=List[AuditEventResponse], tags=["Sharing"])
def get_doctor_audit_events(current_doctor: Dict[str, Any] = Depends(get_current_doctor)):
    """Return audit events associated with the authenticated doctor (no medical report content)."""
    init_db()
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT a.id, a.event_type, a.actor_doctor_id, a.report_id, a.detail, a.created_at_utc
            FROM audit_events a
            LEFT JOIN encrypted_reports r ON r.report_id = a.report_id
            WHERE a.actor_doctor_id = ?
               OR r.sender_doctor_id = ?
               OR r.recipient_doctor_id = ?
            ORDER BY a.id DESC
            LIMIT 100
            """,
            (current_doctor["id"], current_doctor["id"], current_doctor["id"]),
        ).fetchall()
    return [
        AuditEventResponse(
            id=r["id"],
            event_type=r["event_type"],
            actor_doctor_id=r["actor_doctor_id"],
            report_id=r["report_id"],
            detail=r["detail"],
            created_at_utc=r["created_at_utc"],
        )
        for r in rows
    ]
