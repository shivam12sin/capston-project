"""ECG Study persistence and private storage service (Phase 4A)."""

import hashlib
import io
import json
import logging
import os
import re
import uuid
from datetime import datetime, timezone
from typing import List, Optional, Tuple

import numpy as np
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models.audit import AuditEvent
from backend.models.ecg_study import ECGStudy
from backend.schemas import ECGStudyResponse
from backend.security.authorization import require_clinic_membership, require_patient_access
from backend.services.ecg_ingestion import ECGIngestionError, ingest_ecg_upload
from backend.storage import build_storage_key, get_storage_backend


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _audit(db: Session, event_type: str, actor_id: str, detail: str) -> None:
    db.add(
        AuditEvent(
            event_type=event_type,
            actor_doctor_id=actor_id,
            detail=detail,
            created_at_utc=_utc_now_iso(),
        )
    )


def _study_to_response(study: ECGStudy) -> ECGStudyResponse:
    meta_obj = {}
    warnings: List[str] = []
    if study.recording_metadata_json:
        try:
            parsed = json.loads(study.recording_metadata_json)
            warnings = list(parsed.pop("warnings", []))
            meta_obj = parsed
        except Exception:
            meta_obj = {}

    return ECGStudyResponse(
        id=study.id,
        patient_id=study.patient_id,
        clinic_id=study.clinic_id,
        uploaded_by_doctor_id=study.uploaded_by_doctor_id,
        record_label=study.record_label,
        original_filename=study.original_filename,
        source_format=study.source_format,
        content_type=study.content_type,
        file_size_bytes=study.file_size_bytes,
        sampling_rate_hz=study.sampling_rate_hz,
        num_samples=study.num_samples,
        checksum_sha256=study.checksum_sha256,
        ai_analyzable=bool(study.ai_analyzable),
        validation_status=study.validation_status,
        warnings=warnings,
        recording_metadata=meta_obj,
        status=study.status,
        created_at_utc=study.created_at_utc,
    )


def _safe_filename(name: str) -> str:
    base = os.path.basename(name or "upload.bin")
    return re.sub(r"[^a-zA-Z0-9_.\-]", "_", base)[:120] or "upload.bin"


def _safe_cleanup(storage, *keys: Optional[str]) -> None:
    """Best-effort cleanup of stored objects without masking primary exceptions."""
    for key in keys:
        if not key:
            continue
        try:
            storage.delete(key)
        except Exception as cleanup_exc:
            logging.getLogger(__name__).warning("Failed to clean up storage key %s: %s", key, cleanup_exc)


def upload_patient_study(
    db: Session,
    patient_id: str,
    doctor_id: str,
    filename: str,
    raw_bytes: bytes,
    secondary_filename: Optional[str] = None,
    secondary_bytes: Optional[bytes] = None,
    record_label: Optional[str] = None,
) -> ECGStudyResponse:
    patient, _ = require_patient_access(patient_id, doctor_id, db=db)
    if patient.is_archived:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot upload ECG studies to an archived patient.",
        )

    try:
        ingested = ingest_ecg_upload(
            filename=filename,
            raw_bytes=raw_bytes,
            secondary_filename=secondary_filename,
            secondary_bytes=secondary_bytes,
        )
    except ECGIngestionError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    study_id = str(uuid.uuid4())
    safe_name = _safe_filename(filename)
    storage = get_storage_backend()

    orig_ext = os.path.splitext(safe_name)[1].lower() or ".bin"
    orig_key = build_storage_key(patient.clinic_id, study_id, f"original{orig_ext}")
    norm_key: Optional[str] = None

    try:
        storage.put_bytes(orig_key, raw_bytes, content_type=ingested.content_type)
        if ingested.ai_analyzable and ingested.waveform is not None:
            buf = io.BytesIO()
            np.save(buf, ingested.waveform, allow_pickle=False)
            norm_key = build_storage_key(patient.clinic_id, study_id, "normalized_12x1000.npy")
            storage.put_bytes(norm_key, buf.getvalue(), content_type="application/octet-stream")
    except Exception as exc:
        _safe_cleanup(storage, orig_key, norm_key)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to persist study artifact: {exc}",
        )

    checksum = hashlib.sha256(raw_bytes).hexdigest()
    meta_payload = {
        **ingested.metadata,
        "units": ingested.units,
        "duration_seconds": ingested.duration_seconds,
        "lead_names": ingested.lead_names,
        "warnings": ingested.warnings,
    }
    clean_label = (record_label or "").strip() or os.path.splitext(safe_name)[0][:80]

    study = ECGStudy(
        id=study_id,
        patient_id=patient.id,
        clinic_id=patient.clinic_id,
        uploaded_by_doctor_id=doctor_id,
        record_label=clean_label,
        original_filename=safe_name,
        source_format=ingested.source_format,
        content_type=ingested.content_type,
        file_size_bytes=len(raw_bytes),
        sampling_rate_hz=ingested.sampling_rate_hz,
        num_samples=1000 if ingested.ai_analyzable else 0,
        storage_key=orig_key,
        normalized_storage_key=norm_key,
        checksum_sha256=checksum,
        ai_analyzable=ingested.ai_analyzable,
        validation_status=ingested.validation_status,
        recording_metadata_json=json.dumps(meta_payload),
        status="active",
        created_at_utc=_utc_now_iso(),
    )
    try:
        db.add(study)
        _audit(
            db,
            "STUDY_UPLOADED",
            doctor_id,
            f"Uploaded {ingested.source_format} study {study.id} for patient {patient.id}",
        )
        db.commit()
        db.refresh(study)
    except Exception as exc:
        db.rollback()
        _safe_cleanup(storage, orig_key, norm_key)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to record study metadata: {exc}",
        )
    return _study_to_response(study)


def load_normalized_waveform(db: Session, study_id: str, doctor_id: str) -> np.ndarray:
    """Safely load a study's normalized (12, 1000) float32 waveform with allow_pickle=False."""
    study = db.execute(select(ECGStudy).where(ECGStudy.id == study_id)).scalar_one_or_none()
    if study is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ECG study not found.")
    require_clinic_membership(study.clinic_id, doctor_id, db=db)

    if not study.ai_analyzable or not study.normalized_storage_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This study is not AI-analyzable.",
        )

    storage = get_storage_backend()
    raw = storage.get_bytes(study.normalized_storage_key)
    arr = np.load(io.BytesIO(raw), allow_pickle=False)
    if not isinstance(arr, np.ndarray) or arr.shape != (12, 1000) or arr.dtype != np.float32:
        raise ValueError("Stored normalized waveform violates canonical (12, 1000) float32 contract.")
    if not np.isfinite(arr).all():
        raise ValueError("Stored normalized waveform contains non-finite values.")
    return arr


def list_patient_studies(db: Session, patient_id: str, doctor_id: str) -> List[ECGStudyResponse]:
    require_patient_access(patient_id, doctor_id, db=db)
    rows = db.execute(
        select(ECGStudy)
        .where(ECGStudy.patient_id == patient_id, ECGStudy.status == "active")
        .order_by(ECGStudy.created_at_utc.desc())
    ).scalars().all()
    return [_study_to_response(s) for s in rows]


def get_study_detail(db: Session, study_id: str, doctor_id: str) -> ECGStudyResponse:
    study = db.execute(select(ECGStudy).where(ECGStudy.id == study_id)).scalar_one_or_none()
    if study is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ECG study not found.")
    require_clinic_membership(study.clinic_id, doctor_id, db=db)
    return _study_to_response(study)


def download_study_original(db: Session, study_id: str, doctor_id: str) -> Tuple[ECGStudy, bytes]:
    study = db.execute(select(ECGStudy).where(ECGStudy.id == study_id)).scalar_one_or_none()
    if study is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ECG study not found.")
    require_clinic_membership(study.clinic_id, doctor_id, db=db)

    storage = get_storage_backend()
    try:
        data = storage.get_bytes(study.storage_key)
    except FileNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stored study file not found.")

    _audit(db, "STUDY_DOWNLOADED", doctor_id, f"Downloaded study {study.id} ({study.source_format})")
    db.commit()
    return study, data
