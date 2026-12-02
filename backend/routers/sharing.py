"""Multi-doctor encrypted report sharing and audit routes."""

import base64
import json
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException, status

from backend.security.authorization import get_current_doctor
from backend.database import get_connection, init_db, write_audit_event
from backend.schemas import (
    AcknowledgeReportResponse,
    AuditEventResponse,
    ShareReportRequest,
    SharedReportDecryptResponse,
    SharedReportSummary,
)
from ml.security.encryption import (
    AuthenticationError,
    EncryptionError,
    KeyConfigError,
    decrypt_report,
    encrypt_report,
    load_key_from_env,
)
from ml.security.replay_protection import ReplayValidationError, global_replay_cache
from ml.security.report_schema import (
    ExplainableECGReport,
    generate_report_aad,
    validate_semantic_consistency,
)

router = APIRouter()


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


@router.post("/sharing/send", response_model=SharedReportSummary, status_code=status.HTTP_201_CREATED, tags=["Sharing"])
def send_shared_report(
    request: ShareReportRequest,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
):
    """Encrypt and persist an ExplainableECGReport v2.0.0 envelope addressed to a recipient doctor."""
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


@router.get("/sharing/inbox", response_model=List[SharedReportSummary], tags=["Sharing"])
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


@router.get("/sharing/sent", response_model=List[SharedReportSummary], tags=["Sharing"])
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


@router.post("/sharing/{report_id}/decrypt", response_model=SharedReportDecryptResponse, tags=["Sharing"])
def decrypt_shared_report(
    report_id: str,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
):
    """Verify AEAD tag + semantic AAD binding and decrypt a shared report (recipient only)."""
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


@router.post("/sharing/{report_id}/acknowledge", response_model=AcknowledgeReportResponse, tags=["Sharing"])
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


@router.get("/sharing/audit", response_model=List[AuditEventResponse], tags=["Sharing"])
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
