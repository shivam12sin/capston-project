"""
Secure Doctor-to-Doctor Report Sharing Service (Phase 6B).

Implements:
- FINALIZED-only sharing of MedicalReport records.
- Per-share 256-bit DEK envelope encryption wrapped by versioned KEKs (backend/security/keyring.py).
- Immutable encrypted JSON and PDF snapshots with separate fresh 12-byte nonces and canonical AAD.
- Mandatory sender-wide idempotency keys with canonical request hashing (409 on payload mismatch).
- Automatic expiration transition on expired shares before re-sharing.
- Live recipient authorization, active doctor check, expiration, revocation, and audit retention.
"""

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
import os
from typing import Any, Dict, List, Optional, Tuple
import uuid

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from backend.models.audit import AuditEvent
from backend.models.clinic import ClinicMembership
from backend.models.doctor import Doctor
from backend.models.ecg_study import ECGStudy
from backend.models.patient import Patient
from backend.models.report import MedicalReport
from backend.models.sharing import ReportShare
from backend.schemas import (
    ReportShareCreateRequest,
    ReportShareOpenResponse,
    ReportShareResponse,
    ReportShareRevokeRequest,
)
from backend.security.authorization import (
    CLINIC_ROLE_ADMIN,
    CLINIC_ROLE_OWNER,
    require_clinic_membership,
)
from backend.security.keyring import generate_dek, unwrap_dek, wrap_dek
from backend.services.report_service import _build_ai_summary, _load_authorized_report
from backend.storage.private_storage import build_storage_key, get_storage_backend
from ml.security.encryption import AuthenticationError, EncryptionError, KeyConfigError

logger = logging.getLogger(__name__)
_GENERIC_RECIPIENT_ERROR = "Unable to share report with the specified recipient."


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _utc_now_iso() -> str:
    return _utc_now().isoformat()


def _parse_iso_utc(raw: str) -> datetime:
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        raise ValueError("Timestamp must include an explicit UTC/timezone offset.")
    return dt.astimezone(timezone.utc)


def _is_expired(expires_at_utc: Optional[str], now: Optional[datetime] = None) -> bool:
    if not expires_at_utc:
        return False
    ref = now or _utc_now()
    return _parse_iso_utc(expires_at_utc) <= ref


def _audit(
    db: Session,
    event_type: str,
    actor_doctor_id: str,
    share_id: Optional[str],
    detail: str,
) -> None:
    db.add(
        AuditEvent(
            event_type=event_type,
            actor_doctor_id=actor_doctor_id,
            report_id=share_id,
            detail=detail[:500],
            created_at_utc=_utc_now_iso(),
        )
    )


def _build_share_aad(
    *,
    payload_kind: str,
    share_id: str,
    medical_report_id: str,
    sender_doctor_id: str,
    recipient_doctor_id: str,
    report_version_snapshot: int,
    report_pdf_checksum_sha256: Optional[str],
    kek_version: str,
    sent_at_utc: str,
    expires_at_utc: Optional[str],
) -> bytes:
    """Canonical sorted-JSON AAD bound identically during encryption and decryption."""
    aad_obj = {
        "payload_kind": payload_kind,
        "share_id": share_id,
        "medical_report_id": medical_report_id,
        "sender_doctor_id": sender_doctor_id,
        "recipient_doctor_id": recipient_doctor_id,
        "report_version_snapshot": report_version_snapshot,
        "report_pdf_checksum_sha256": report_pdf_checksum_sha256 or "",
        "kek_version": kek_version,
        "sent_at_utc": sent_at_utc,
        "expires_at_utc": expires_at_utc or "",
    }
    return json.dumps(aad_obj, sort_keys=True, separators=(",", ":")).encode("utf-8")


def compute_share_request_hash(
    *,
    medical_report_id: str,
    recipient_doctor_id: str,
    include_pdf: bool,
    expires_in_hours: Optional[int],
    expires_at_utc_input: Optional[str],
    share_note: Optional[str],
) -> str:
    """Canonical SHA-256 hash of share request parameters for strict idempotency."""
    canonical = {
        "medical_report_id": medical_report_id,
        "recipient_doctor_id": recipient_doctor_id,
        "include_pdf": bool(include_pdf),
        "expires_in_hours": expires_in_hours,
        "expires_at_utc": (expires_at_utc_input or "").strip() or None,
        "share_note": (share_note or "").strip() or None,
    }
    raw = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _doctor_info(db: Session, doctor_id: Optional[str]) -> Tuple[Optional[str], Optional[str]]:
    if not doctor_id:
        return None, None
    doc = db.execute(select(Doctor).where(Doctor.id == doctor_id)).scalar_one_or_none()
    if doc is None:
        return None, None
    return doc.full_name, doc.email


def _share_to_response(db: Session, share: ReportShare) -> ReportShareResponse:
    sender_name, sender_email = _doctor_info(db, share.sender_doctor_id)
    recip_name, recip_email = _doctor_info(db, share.recipient_doctor_id)
    return ReportShareResponse(
        share_id=share.report_id,
        medical_report_id=share.medical_report_id,
        source_clinic_id=share.source_clinic_id,
        sender_doctor_id=share.sender_doctor_id,
        sender_name=sender_name,
        sender_email=sender_email,
        recipient_doctor_id=share.recipient_doctor_id,
        recipient_name=recip_name,
        recipient_email=recip_email,
        report_version_snapshot=share.report_version_snapshot,
        report_pdf_checksum_sha256=share.report_pdf_checksum_sha256,
        include_pdf=share.include_pdf,
        share_note=share.share_note,
        status=share.status,
        version=share.version,
        sent_at_utc=share.sent_at_utc,
        expires_at_utc=share.expires_at_utc,
        acknowledged_at_utc=share.acknowledged_at_utc,
        revoked_at_utc=share.revoked_at_utc,
        revoked_by_doctor_id=share.revoked_by_doctor_id,
        last_accessed_at_utc=share.last_accessed_at_utc,
    )


def _resolve_expiration(payload: ReportShareCreateRequest, now: datetime) -> Optional[str]:
    if payload.expires_in_hours is not None and payload.expires_at_utc is not None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Provide either expires_in_hours or expires_at_utc, not both.",
        )
    if payload.expires_in_hours is not None:
        return (now + timedelta(hours=payload.expires_in_hours)).isoformat()
    if payload.expires_at_utc is not None:
        try:
            dt = _parse_iso_utc(payload.expires_at_utc.strip())
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Invalid expires_at_utc timestamp: {exc}",
            )
        if dt <= now:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="expires_at_utc must be in the future.",
            )
        if dt > now + timedelta(hours=720):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="expires_at_utc cannot exceed 720 hours (30 days) from now.",
            )
        return dt.isoformat()
    return None


def _resolve_recipient(db: Session, payload: ReportShareCreateRequest, sender_id: str) -> Doctor:
    if not payload.recipient_email and not payload.recipient_doctor_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Either recipient_email or recipient_doctor_id is required.",
        )
    recipient: Optional[Doctor] = None
    if payload.recipient_doctor_id:
        recipient = db.execute(
            select(Doctor).where(Doctor.id == payload.recipient_doctor_id.strip())
        ).scalar_one_or_none()
    elif payload.recipient_email:
        norm_email = payload.recipient_email.strip().lower()
        recipient = db.execute(select(Doctor).where(Doctor.email == norm_email)).scalar_one_or_none()

    if recipient is None or recipient.status != "active" or recipient.id == sender_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_GENERIC_RECIPIENT_ERROR,
        )
    return recipient


def _safe_delete_snapshot(storage, key: Optional[str]) -> None:
    if not key:
        return
    try:
        storage.delete(key)
    except Exception as exc:
        logger.warning("Failed to clean up orphaned share PDF snapshot %s: %s", key, exc)


def create_report_share(
    db: Session,
    report_id: str,
    sender_doctor_id: str,
    payload: ReportShareCreateRequest,
) -> ReportShareResponse:
    """Create an encrypted, immutable snapshot share for a FINALIZED MedicalReport."""
    clean_idem = (payload.idempotency_key or "").strip()
    if len(clean_idem) < 8:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="idempotency_key must be at least 8 non-whitespace characters.",
        )

    # Phase 1: Short DB validation (no open write transaction during encryption/storage)
    report, study, patient = _load_authorized_report(db, report_id, sender_doctor_id)
    require_clinic_membership(study.clinic_id, sender_doctor_id, db=db)

    if report.status != "FINALIZED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Only FINALIZED medical reports can be shared (current status: '{report.status}').",
        )
    if not report.pdf_storage_key or not report.pdf_checksum_sha256:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Finalized report PDF artifact is missing and cannot be shared.",
        )

    recipient = _resolve_recipient(db, payload, sender_doctor_id)
    now = _utc_now()
    expires_at_iso = _resolve_expiration(payload, now)
    clean_note = (payload.share_note or "").strip() or None

    req_hash = compute_share_request_hash(
        medical_report_id=report.id,
        recipient_doctor_id=recipient.id,
        include_pdf=payload.include_pdf,
        expires_in_hours=payload.expires_in_hours,
        expires_at_utc_input=payload.expires_at_utc,
        share_note=clean_note,
    )

    # Check sender-wide idempotency before doing crypto/storage work
    existing_idem = db.execute(
        select(ReportShare).where(
            ReportShare.sender_doctor_id == sender_doctor_id,
            ReportShare.idempotency_key == clean_idem,
        )
    ).scalar_one_or_none()
    if existing_idem is not None:
        if existing_idem.request_hash != req_hash:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="idempotency_key has already been used with different share parameters.",
            )
        return _share_to_response(db, existing_idem)

    # Transition any expired active share for (report, recipient) so re-sharing is not blocked
    existing_active = db.execute(
        select(ReportShare).where(
            ReportShare.medical_report_id == report.id,
            ReportShare.recipient_doctor_id == recipient.id,
            ReportShare.status.in_(["sent", "acknowledged"]),
        )
    ).scalar_one_or_none()
    if existing_active is not None:
        if _is_expired(existing_active.expires_at_utc, now=now):
            existing_active.status = "expired"
            _audit(
                db,
                "SHARE_EXPIRED",
                sender_doctor_id,
                existing_active.report_id,
                f"Share {existing_active.report_id} transitioned to expired before re-sharing",
            )
            db.commit()
        else:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An active share already exists for this report and recipient.",
            )

    # Build immutable JSON snapshot (minimal patient info, no unnecessary PII)
    author_name, _ = _doctor_info(db, report.author_doctor_id)
    reviewer_name, _ = _doctor_info(db, report.reviewed_by_doctor_id)
    finalizer_name, _ = _doctor_info(db, report.finalized_by_doctor_id)
    ai_summary_model = _build_ai_summary(db, report)

    snapshot_payload = {
        "snapshot_version": "1.0.0",
        "medical_report_id": report.id,
        "report_version_snapshot": report.version,
        "report_scope": report.report_scope,
        "report_pdf_checksum_sha256": report.pdf_checksum_sha256,
        "patient": {
            "patient_code": patient.patient_code,
            "sex": patient.sex,
        },
        "study": {
            "record_label": study.record_label,
            "source_format": study.source_format,
            "sampling_rate_hz": study.sampling_rate_hz,
            "num_samples": study.num_samples,
        },
        "ai_analysis_summary": ai_summary_model.model_dump() if ai_summary_model is not None else None,
        "clinician_review": {
            "clinical_interpretation": report.clinical_interpretation,
            "recommendations": report.recommendations,
            "doctor_notes": report.doctor_notes,
            "author_doctor_name": author_name,
            "reviewed_by_doctor_name": reviewer_name,
            "reviewed_at_utc": report.reviewed_at_utc,
            "finalized_by_doctor_name": finalizer_name,
            "finalized_at_utc": report.finalized_at_utc,
        },
    }

    report_id_val = report.id
    report_version_val = report.version
    report_checksum_val = report.pdf_checksum_sha256
    report_pdf_key = report.pdf_storage_key
    clinic_id_val = study.clinic_id
    study_id_val = study.id
    db.rollback()

    # Phase 2: Read finalized PDF, encrypt JSON + PDF snapshots with fresh nonces outside DB tx
    storage = get_storage_backend()
    share_id = f"shr_{uuid.uuid4().hex[:16]}"
    sent_at_iso = now.isoformat()
    pdf_snapshot_key: Optional[str] = None
    pdf_nonce_b64: Optional[str] = None

    try:
        dek = generate_dek()
        kek_version, wrapped_dek_b64 = wrap_dek(dek, share_id=share_id)

        json_aad = _build_share_aad(
            payload_kind="json_snapshot",
            share_id=share_id,
            medical_report_id=report_id_val,
            sender_doctor_id=sender_doctor_id,
            recipient_doctor_id=recipient.id,
            report_version_snapshot=report_version_val,
            report_pdf_checksum_sha256=report_checksum_val,
            kek_version=kek_version,
            sent_at_utc=sent_at_iso,
            expires_at_utc=expires_at_iso,
        )
        json_nonce = os.urandom(12)
        json_plain = json.dumps(snapshot_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        json_ct = AESGCM(dek).encrypt(json_nonce, json_plain, json_aad)
        nonce_b64 = base64.b64encode(json_nonce).decode("utf-8")
        ciphertext_b64 = base64.b64encode(json_ct).decode("utf-8")
        aad_b64 = base64.b64encode(json_aad).decode("utf-8")

        if payload.include_pdf:
            pdf_plain = storage.get_bytes(report_pdf_key)
            if hashlib.sha256(pdf_plain).hexdigest() != report_checksum_val:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Source finalized PDF failed SHA-256 integrity verification.",
                )
            pdf_aad = _build_share_aad(
                payload_kind="pdf_snapshot",
                share_id=share_id,
                medical_report_id=report_id_val,
                sender_doctor_id=sender_doctor_id,
                recipient_doctor_id=recipient.id,
                report_version_snapshot=report_version_val,
                report_pdf_checksum_sha256=report_checksum_val,
                kek_version=kek_version,
                sent_at_utc=sent_at_iso,
                expires_at_utc=expires_at_iso,
            )
            pdf_nonce = os.urandom(12)
            pdf_ct = AESGCM(dek).encrypt(pdf_nonce, pdf_plain, pdf_aad)
            pdf_nonce_b64 = base64.b64encode(pdf_nonce).decode("utf-8")
            attempt_id = uuid.uuid4().hex[:12]
            pdf_snapshot_key = build_storage_key(
                clinic_id_val, study_id_val, f"share_{share_id}_{attempt_id}.enc"
            )
            storage.put_bytes(pdf_snapshot_key, pdf_ct, content_type="application/octet-stream")
    except HTTPException:
        _safe_delete_snapshot(storage, pdf_snapshot_key)
        raise
    except KeyConfigError as exc:
        _safe_delete_snapshot(storage, pdf_snapshot_key)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Encryption keyring configuration error: {exc}",
        )
    except Exception as exc:
        _safe_delete_snapshot(storage, pdf_snapshot_key)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to encrypt report share snapshot: {exc}",
        )

    # Phase 3: Atomic DB insert with idempotency & race cleanup
    share = ReportShare(
        report_id=share_id,
        medical_report_id=report_id_val,
        source_clinic_id=clinic_id_val,
        sender_doctor_id=sender_doctor_id,
        recipient_doctor_id=recipient.id,
        kek_version=kek_version,
        wrapped_dek_b64=wrapped_dek_b64,
        nonce_b64=nonce_b64,
        ciphertext_b64=ciphertext_b64,
        aad_b64=aad_b64,
        report_version_snapshot=report_version_val,
        report_pdf_checksum_sha256=report_checksum_val,
        pdf_snapshot_storage_key=pdf_snapshot_key,
        pdf_nonce_b64=pdf_nonce_b64,
        share_note=clean_note,
        include_pdf=payload.include_pdf,
        idempotency_key=clean_idem,
        request_hash=req_hash,
        status="sent",
        sent_at_utc=sent_at_iso,
        expires_at_utc=expires_at_iso,
        version=1,
    )
    db.add(share)
    _audit(
        db,
        "SHARE_CREATED",
        sender_doctor_id,
        share_id,
        f"Shared finalized report {report_id_val} with recipient {recipient.id}",
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        _safe_delete_snapshot(storage, pdf_snapshot_key)

        winner_idem = db.execute(
            select(ReportShare).where(
                ReportShare.sender_doctor_id == sender_doctor_id,
                ReportShare.idempotency_key == clean_idem,
            )
        ).scalar_one_or_none()
        if winner_idem is not None:
            if winner_idem.request_hash != req_hash:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="idempotency_key has already been used with different share parameters.",
                )
            return _share_to_response(db, winner_idem)

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An active share already exists for this report and recipient.",
        )
    except Exception:
        db.rollback()
        _safe_delete_snapshot(storage, pdf_snapshot_key)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to persist report share.",
        )

    db.refresh(share)
    return _share_to_response(db, share)


def list_report_shares(db: Session, report_id: str, doctor_id: str) -> List[ReportShareResponse]:
    report, study, _ = _load_authorized_report(db, report_id, doctor_id)
    require_clinic_membership(study.clinic_id, doctor_id, db=db)
    rows = (
        db.execute(
            select(ReportShare)
            .where(ReportShare.medical_report_id == report.id)
            .order_by(ReportShare.sent_at_utc.desc())
        )
        .scalars()
        .all()
    )
    return [_share_to_response(db, r) for r in rows]


def list_inbox_shares(db: Session, doctor_id: str) -> List[ReportShareResponse]:
    rows = (
        db.execute(
            select(ReportShare)
            .where(ReportShare.recipient_doctor_id == doctor_id)
            .order_by(ReportShare.sent_at_utc.desc())
        )
        .scalars()
        .all()
    )
    return [_share_to_response(db, r) for r in rows]


def list_sent_shares(db: Session, doctor_id: str) -> List[ReportShareResponse]:
    rows = (
        db.execute(
            select(ReportShare)
            .where(ReportShare.sender_doctor_id == doctor_id)
            .order_by(ReportShare.sent_at_utc.desc())
        )
        .scalars()
        .all()
    )
    return [_share_to_response(db, r) for r in rows]


def _authorize_recipient_share(db: Session, share_id: str, doctor_id: str) -> ReportShare:
    share = db.execute(select(ReportShare).where(ReportShare.report_id == share_id)).scalar_one_or_none()
    if share is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shared report not found.")

    if share.recipient_doctor_id != doctor_id:
        _audit(db, "ACCESS_DENIED", doctor_id, share_id, "Non-recipient access attempt on share")
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: only the intended recipient doctor may access this share.",
        )

    recip = db.execute(select(Doctor).where(Doctor.id == doctor_id)).scalar_one_or_none()
    if recip is None or recip.status != "active":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Doctor account is inactive.")

    if share.status == "revoked":
        _audit(db, "ACCESS_DENIED", doctor_id, share_id, "Access attempt on revoked share")
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: this share has been revoked.",
        )

    if share.status == "expired" or _is_expired(share.expires_at_utc):
        if share.status != "expired":
            share.status = "expired"
            _audit(db, "SHARE_EXPIRED", doctor_id, share_id, "Share expired prior to access")
            db.commit()
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="This shared report has expired.",
        )

    return share


def open_share(db: Session, share_id: str, doctor_id: str) -> ReportShareOpenResponse:
    """Verify recipient authorization, unwrap DEK, and decrypt the immutable JSON snapshot."""
    share = _authorize_recipient_share(db, share_id, doctor_id)

    try:
        dek = unwrap_dek(
            share.wrapped_dek_b64, share_id=share.report_id, kek_version=share.kek_version
        )
        expected_aad = _build_share_aad(
            payload_kind="json_snapshot",
            share_id=share.report_id,
            medical_report_id=share.medical_report_id or "",
            sender_doctor_id=share.sender_doctor_id,
            recipient_doctor_id=share.recipient_doctor_id,
            report_version_snapshot=share.report_version_snapshot or 0,
            report_pdf_checksum_sha256=share.report_pdf_checksum_sha256,
            kek_version=share.kek_version,
            sent_at_utc=share.sent_at_utc,
            expires_at_utc=share.expires_at_utc,
        )
        nonce = base64.b64decode(share.nonce_b64)
        ct = base64.b64decode(share.ciphertext_b64)
        plain_bytes = AESGCM(dek).decrypt(nonce, ct, expected_aad)
        snapshot = json.loads(plain_bytes.decode("utf-8"))
    except KeyConfigError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Decryption keyring error: {exc}",
        )
    except (AuthenticationError, InvalidTag, EncryptionError, ValueError) as exc:
        _audit(
            db,
            "TAMPER_OR_REPLAY_REJECTED",
            doctor_id,
            share.report_id,
            f"Share snapshot authentication failed: {exc}",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Shared report integrity verification failed.",
        )

    share.last_accessed_at_utc = _utc_now_iso()
    _audit(db, "SHARE_ACCESSED", doctor_id, share.report_id, "Recipient decrypted shared report snapshot")
    db.commit()
    db.refresh(share)

    return ReportShareOpenResponse(
        share=_share_to_response(db, share),
        snapshot=snapshot,
        verification={
            "cryptographic_auth": True,
            "kek_version": share.kek_version,
            "recipient_authorized": True,
        },
    )


def download_share_pdf(db: Session, share_id: str, doctor_id: str) -> Tuple[ReportShare, bytes]:
    """Verify recipient authorization, decrypt PDF snapshot, and verify SHA-256 before streaming."""
    share = _authorize_recipient_share(db, share_id, doctor_id)
    if not share.include_pdf or not share.pdf_snapshot_storage_key or not share.pdf_nonce_b64:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No PDF snapshot is attached to this share.",
        )

    storage = get_storage_backend()
    try:
        pdf_ct = storage.get_bytes(share.pdf_snapshot_storage_key)
    except FileNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Encrypted share PDF snapshot was not found in private storage.",
        )

    try:
        dek = unwrap_dek(
            share.wrapped_dek_b64, share_id=share.report_id, kek_version=share.kek_version
        )
        pdf_aad = _build_share_aad(
            payload_kind="pdf_snapshot",
            share_id=share.report_id,
            medical_report_id=share.medical_report_id or "",
            sender_doctor_id=share.sender_doctor_id,
            recipient_doctor_id=share.recipient_doctor_id,
            report_version_snapshot=share.report_version_snapshot or 0,
            report_pdf_checksum_sha256=share.report_pdf_checksum_sha256,
            kek_version=share.kek_version,
            sent_at_utc=share.sent_at_utc,
            expires_at_utc=share.expires_at_utc,
        )
        pdf_nonce = base64.b64decode(share.pdf_nonce_b64)
        pdf_plain = AESGCM(dek).decrypt(pdf_nonce, pdf_ct, pdf_aad)
    except KeyConfigError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Decryption keyring error: {exc}",
        )
    except (AuthenticationError, InvalidTag, EncryptionError, ValueError) as exc:
        _audit(
            db,
            "TAMPER_OR_REPLAY_REJECTED",
            doctor_id,
            share.report_id,
            f"Share PDF snapshot authentication failed: {exc}",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Shared PDF integrity verification failed.",
        )

    if (
        not share.report_pdf_checksum_sha256
        or hashlib.sha256(pdf_plain).hexdigest() != share.report_pdf_checksum_sha256
    ):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Decrypted shared PDF failed SHA-256 checksum verification.",
        )

    share.last_accessed_at_utc = _utc_now_iso()
    _audit(db, "SHARE_PDF_DOWNLOADED", doctor_id, share.report_id, "Recipient downloaded shared PDF")
    db.commit()
    return share, pdf_plain


def acknowledge_share(db: Session, share_id: str, doctor_id: str) -> ReportShareResponse:
    share = _authorize_recipient_share(db, share_id, doctor_id)
    if share.status == "acknowledged":
        return _share_to_response(db, share)

    share.status = "acknowledged"
    share.acknowledged_at_utc = _utc_now_iso()
    _audit(db, "SHARE_ACKNOWLEDGED", doctor_id, share.report_id, "Recipient acknowledged shared report")
    try:
        db.commit()
    except StaleDataError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Concurrent modification detected while acknowledging share.",
        )
    db.refresh(share)
    return _share_to_response(db, share)


def revoke_share(
    db: Session,
    share_id: str,
    doctor_id: str,
    payload: ReportShareRevokeRequest,
) -> ReportShareResponse:
    share = db.execute(select(ReportShare).where(ReportShare.report_id == share_id)).scalar_one_or_none()
    if share is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shared report not found.")

    is_sender_member = False
    is_clinic_admin = False
    if share.source_clinic_id:
        mem = db.execute(
            select(ClinicMembership).where(
                ClinicMembership.clinic_id == share.source_clinic_id,
                ClinicMembership.doctor_id == doctor_id,
                ClinicMembership.status == "active",
            )
        ).scalar_one_or_none()
        if mem is not None:
            is_sender_member = share.sender_doctor_id == doctor_id
            is_clinic_admin = mem.role in {CLINIC_ROLE_OWNER, CLINIC_ROLE_ADMIN}
    elif share.sender_doctor_id == doctor_id:
        is_sender_member = True

    if not (is_sender_member or is_clinic_admin):
        _audit(db, "ACCESS_DENIED", doctor_id, share_id, "Unauthorized share revocation attempt")
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: only the active sender or a clinic OWNER/ADMIN may revoke this share.",
        )

    if share.version != payload.expected_version:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Concurrent modification detected (expected version {payload.expected_version}, "
                f"current version {share.version})."
            ),
        )

    if share.status == "revoked":
        return _share_to_response(db, share)

    share.status = "revoked"
    share.revoked_at_utc = _utc_now_iso()
    share.revoked_by_doctor_id = doctor_id
    event_type = "SHARE_ADMIN_REVOKED" if (is_clinic_admin and share.sender_doctor_id != doctor_id) else "SHARE_REVOKED"
    _audit(db, event_type, doctor_id, share.report_id, f"Share revoked by {doctor_id}")
    try:
        db.commit()
    except StaleDataError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Concurrent modification detected while revoking share.",
        )
    db.refresh(share)
    return _share_to_response(db, share)
