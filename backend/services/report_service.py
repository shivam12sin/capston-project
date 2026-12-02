"""
Medical Report Lifecycle Service (Phase 5B).

Manages doctor-authored clinical interpretation, draft creation from COMPLETED
AI analyses, explicit DRAFT -> REVIEWED transitions, optimistic concurrency
(version_id_col -> HTTP 409 on StaleDataError), strict clinic authorization,
and audit logging. PDF generation and finalization belong to Phase 5C.
"""

from datetime import datetime, timezone
import hashlib
import json
import logging
import threading
from typing import Dict, List, Optional
import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from backend.models.audit import AuditEvent
from backend.models.doctor import Doctor
from backend.models.ecg_study import ECGStudy
from backend.models.explanation import Explanation
from backend.models.patient import Patient
from backend.models.prediction import Prediction
from backend.models.report import MedicalReport
from backend.schemas import (
    MedicalReportAIAnalysisSummary,
    MedicalReportCreateRequest,
    MedicalReportFinalizeRequest,
    MedicalReportResponse,
    MedicalReportUpdateRequest,
)
from backend.security.authorization import require_clinic_membership, require_patient_access
from backend.services.analysis_service import (
    ANALYSIS_DISCLAIMER,
    _load_authorized_study,
    _prediction_to_response,
)
from backend.services.pdf_report_service import generate_medical_report_pdf
from backend.storage.private_storage import build_storage_key, get_storage_backend

ALLOWED_REPORT_SCOPES = {"summary", "full_explainable"}
logger = logging.getLogger(__name__)
_report_locks_guard = threading.Lock()
_report_locks: Dict[str, threading.Lock] = {}


def _get_report_lock(report_id: str) -> threading.Lock:
    with _report_locks_guard:
        lock = _report_locks.get(report_id)
        if lock is None:
            lock = threading.Lock()
            _report_locks[report_id] = lock
        return lock


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _audit(
    db: Session,
    event_type: str,
    actor_doctor_id: str,
    report_id: str,
    detail: str,
) -> None:
    db.add(
        AuditEvent(
            event_type=event_type,
            actor_doctor_id=actor_doctor_id,
            report_id=report_id,
            detail=detail[:500],
            created_at_utc=_utc_now_iso(),
        )
    )


def _doctor_name(db: Session, doctor_id: Optional[str]) -> Optional[str]:
    if not doctor_id:
        return None
    doc = db.execute(select(Doctor).where(Doctor.id == doctor_id)).scalar_one_or_none()
    return doc.full_name if doc is not None else None


def _validate_scope(scope: str) -> str:
    clean = (scope or "").strip()
    if clean not in ALLOWED_REPORT_SCOPES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Invalid report_scope '{scope}'. Expected one of: {sorted(ALLOWED_REPORT_SCOPES)}.",
        )
    return clean


def _build_ai_summary(db: Session, report: MedicalReport) -> Optional[MedicalReportAIAnalysisSummary]:
    if not report.prediction_id:
        return None
    pred = db.execute(select(Prediction).where(Prediction.id == report.prediction_id)).scalar_one_or_none()
    if pred is None:
        return None

    ana = _prediction_to_response(db, pred)
    exp: Optional[Explanation] = None
    if report.explanation_id:
        exp = db.execute(
            select(Explanation).where(
                Explanation.id == report.explanation_id,
                Explanation.prediction_id == pred.id,
            )
        ).scalar_one_or_none()
    elif ana.has_explanation:
        exp = db.execute(
            select(Explanation).where(Explanation.prediction_id == pred.id)
        ).scalars().first()

    top_leads: List[Dict] = []
    if exp is not None and exp.top_leads_json:
        try:
            top_leads = json.loads(exp.top_leads_json)
        except json.JSONDecodeError:
            top_leads = []

    return MedicalReportAIAnalysisSummary(
        analysis_id=ana.id,
        status=ana.status,
        predicted_class=ana.predicted_class,
        predicted_class_probability=ana.predicted_class_probability,
        probabilities=ana.probabilities,
        model_name=ana.model_name,
        model_version=ana.model_version,
        temperature=ana.temperature,
        has_explanation=exp is not None,
        explanation_id=exp.id if exp is not None else None,
        explanation_target_class=exp.target_class if exp is not None else None,
        peak_activation_time_s=exp.peak_activation_time_s if exp is not None else None,
        top_activating_leads=top_leads,
        disclaimer=ANALYSIS_DISCLAIMER,
        completed_at_utc=ana.completed_at_utc,
    )


def _report_to_response(db: Session, report: MedicalReport) -> MedicalReportResponse:
    return MedicalReportResponse(
        id=report.id,
        study_id=report.study_id,
        patient_id=report.patient_id,
        clinic_id=report.clinic_id,
        prediction_id=report.prediction_id,
        explanation_id=report.explanation_id,
        status=report.status,
        report_scope=report.report_scope,
        version=report.version,
        schema_version=report.schema_version,
        author_doctor_id=report.author_doctor_id,
        author_doctor_name=_doctor_name(db, report.author_doctor_id),
        clinical_interpretation=report.clinical_interpretation,
        recommendations=report.recommendations,
        doctor_notes=report.doctor_notes,
        reviewed_by_doctor_id=report.reviewed_by_doctor_id,
        reviewed_by_doctor_name=_doctor_name(db, report.reviewed_by_doctor_id),
        reviewed_at_utc=report.reviewed_at_utc,
        finalized_by_doctor_id=report.finalized_by_doctor_id,
        finalized_by_doctor_name=_doctor_name(db, report.finalized_by_doctor_id),
        finalized_at_utc=report.finalized_at_utc,
        has_pdf=bool(report.pdf_storage_key),
        pdf_checksum_sha256=report.pdf_checksum_sha256,
        pdf_generated_at_utc=report.pdf_generated_at_utc,
        ai_analysis_summary=_build_ai_summary(db, report),
        created_at_utc=report.created_at_utc,
        updated_at_utc=report.updated_at_utc,
    )


def _load_authorized_report(
    db: Session,
    report_id: str,
    doctor_id: str,
) -> tuple[MedicalReport, ECGStudy, Patient]:
    report = db.execute(select(MedicalReport).where(MedicalReport.id == report_id)).scalar_one_or_none()
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Medical report not found.")

    study, patient = _load_authorized_study(db, report.study_id, doctor_id)
    if (
        report.study_id != study.id
        or report.patient_id != patient.id
        or report.clinic_id != study.clinic_id
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Medical report relationship mismatch.",
        )

    if report.prediction_id:
        pred = db.execute(
            select(Prediction).where(Prediction.id == report.prediction_id)
        ).scalar_one_or_none()
        if (
            pred is None
            or pred.study_id != study.id
            or (pred.patient_id and pred.patient_id != patient.id)
            or (pred.clinic_id and pred.clinic_id != study.clinic_id)
        ):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Linked AI analysis relationship mismatch.",
            )

    return report, study, patient


def create_draft_report(
    db: Session,
    analysis_id: str,
    doctor_id: str,
    payload: MedicalReportCreateRequest,
) -> MedicalReportResponse:
    """Create a DRAFT MedicalReport anchored to a COMPLETED AI analysis."""
    pred = db.execute(select(Prediction).where(Prediction.id == analysis_id)).scalar_one_or_none()
    if pred is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="AI analysis not found.")

    study, patient = _load_authorized_study(db, pred.study_id, doctor_id)
    if (
        (pred.patient_id and pred.patient_id != patient.id)
        or (pred.clinic_id and pred.clinic_id != study.clinic_id)
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="AI analysis does not match the study's patient and clinic.",
        )

    if pred.status != "COMPLETED":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot create a medical report from analysis in status '{pred.status}'.",
        )

    existing_report = db.execute(
        select(MedicalReport).where(MedicalReport.prediction_id == pred.id)
    ).scalar_one_or_none()
    if existing_report is not None:
        return _report_to_response(db, existing_report)

    scope = _validate_scope(payload.report_scope)

    resolved_explanation_id: Optional[str] = None
    if payload.explanation_id:
        exp = db.execute(
            select(Explanation).where(
                Explanation.id == payload.explanation_id,
                Explanation.prediction_id == pred.id,
            )
        ).scalar_one_or_none()
        if exp is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Specified explanation does not belong to the selected AI analysis.",
            )
        resolved_explanation_id = exp.id
    else:
        exp = db.execute(
            select(Explanation).where(Explanation.prediction_id == pred.id)
        ).scalars().first()
        if exp is not None:
            resolved_explanation_id = exp.id

    now_iso = _utc_now_iso()
    report = MedicalReport(
        id=f"rep_{uuid.uuid4().hex[:16]}",
        study_id=study.id,
        patient_id=patient.id,
        clinic_id=study.clinic_id,
        author_doctor_id=doctor_id,
        prediction_id=pred.id,
        explanation_id=resolved_explanation_id,
        status="DRAFT",
        report_scope=scope,
        clinical_interpretation=(
            payload.clinical_interpretation.strip()
            if payload.clinical_interpretation is not None
            else None
        ),
        recommendations=(
            payload.recommendations.strip() if payload.recommendations is not None else None
        ),
        doctor_notes=(
            payload.doctor_notes.strip() if payload.doctor_notes is not None else None
        ),
        version=1,
        created_at_utc=now_iso,
        updated_at_utc=now_iso,
    )
    db.add(report)
    _audit(
        db,
        "REPORT_DRAFT_CREATED",
        doctor_id,
        report.id,
        f"Created DRAFT medical report {report.id} for analysis {pred.id} (study {study.id})",
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        concurrent_report = db.execute(
            select(MedicalReport).where(MedicalReport.prediction_id == pred.id)
        ).scalar_one_or_none()
        if concurrent_report is not None:
            return _report_to_response(db, concurrent_report)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A medical report already exists for this analysis.",
        )
    db.refresh(report)
    return _report_to_response(db, report)


def list_patient_reports(db: Session, patient_id: str, doctor_id: str) -> List[MedicalReportResponse]:
    patient, _ = require_patient_access(patient_id, doctor_id, db=db)
    rows = (
        db.execute(
            select(MedicalReport)
            .where(
                MedicalReport.patient_id == patient.id,
                MedicalReport.clinic_id == patient.clinic_id,
            )
            .order_by(MedicalReport.created_at_utc.desc())
        )
        .scalars()
        .all()
    )
    return [_report_to_response(db, row) for row in rows]


def list_study_reports(db: Session, study_id: str, doctor_id: str) -> List[MedicalReportResponse]:
    study, patient = _load_authorized_study(db, study_id, doctor_id)
    rows = (
        db.execute(
            select(MedicalReport)
            .where(
                MedicalReport.study_id == study.id,
                MedicalReport.patient_id == patient.id,
                MedicalReport.clinic_id == study.clinic_id,
            )
            .order_by(MedicalReport.created_at_utc.desc())
        )
        .scalars()
        .all()
    )
    return [_report_to_response(db, row) for row in rows]


def get_report_detail(db: Session, report_id: str, doctor_id: str) -> MedicalReportResponse:
    report, _, _ = _load_authorized_report(db, report_id, doctor_id)
    return _report_to_response(db, report)


def update_report(
    db: Session,
    report_id: str,
    doctor_id: str,
    payload: MedicalReportUpdateRequest,
) -> MedicalReportResponse:
    """Update permitted draft fields and/or transition DRAFT -> REVIEWED with optimistic concurrency."""
    report, study, _ = _load_authorized_report(db, report_id, doctor_id)
    require_clinic_membership(study.clinic_id, doctor_id, db=db)

    if report.status == "FINALIZED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Finalized medical reports are immutable and cannot be modified.",
        )

    if report.version != payload.expected_version:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Concurrent modification detected (expected version {payload.expected_version}, "
                f"current version {report.version}). Reload the report and retry."
            ),
        )

    content_changed = False
    if payload.report_scope is not None:
        new_scope = _validate_scope(payload.report_scope)
        if new_scope != report.report_scope:
            report.report_scope = new_scope
            content_changed = True
    if payload.clinical_interpretation is not None:
        new_interp = payload.clinical_interpretation.strip()
        if new_interp != (report.clinical_interpretation or ""):
            report.clinical_interpretation = new_interp
            content_changed = True
    if payload.recommendations is not None:
        new_rec = payload.recommendations.strip()
        if new_rec != (report.recommendations or ""):
            report.recommendations = new_rec
            content_changed = True
    if payload.doctor_notes is not None:
        new_notes = payload.doctor_notes.strip()
        if new_notes != (report.doctor_notes or ""):
            report.doctor_notes = new_notes
            content_changed = True

    now_iso = _utc_now_iso()
    event_type = "REPORT_UPDATED"
    audit_detail = f"Updated {report.status} medical report {report.id}"

    if payload.target_status is not None:
        target = payload.target_status.strip().upper()
        if target == "FINALIZED":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Direct transition to FINALIZED is not permitted; finalization is handled separately after review.",
            )
        if target != "REVIEWED":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid lifecycle transition from '{report.status}' to '{target}'.",
            )
        if report.status != "DRAFT" and not (content_changed and payload.review_attestation):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Report is already in status '{report.status}' and cannot transition to 'REVIEWED'.",
            )
        if not payload.review_attestation:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Explicit review_attestation=true is required to mark a report REVIEWED.",
            )
        if not (report.clinical_interpretation or "").strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Doctor clinical_interpretation is required before marking a report REVIEWED.",
            )
        report.status = "REVIEWED"
        report.reviewed_by_doctor_id = doctor_id
        report.reviewed_at_utc = now_iso
        event_type = "REPORT_REVIEWED"
        audit_detail = f"Doctor {doctor_id} reviewed and attested medical report {report.id}"
    elif report.status == "REVIEWED" and content_changed:
        # Modifying a REVIEWED report without re-attestation invalidates the prior review
        report.status = "DRAFT"
        report.reviewed_by_doctor_id = None
        report.reviewed_at_utc = None
        event_type = "REPORT_REVIEW_INVALIDATED"
        audit_detail = (
            f"Content modified on REVIEWED report {report.id}; prior review invalidated and returned to DRAFT"
        )

    report.updated_at_utc = now_iso
    _audit(db, event_type, doctor_id, report.id, audit_detail)

    try:
        db.commit()
    except StaleDataError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Concurrent modification detected while saving report. Reload the report and retry.",
        )

    db.refresh(report)
    return _report_to_response(db, report)


def prepare_finalization_context(
    db: Session,
    report_id: str,
    doctor_id: str,
) -> tuple[MedicalReport, ECGStudy, Patient]:
    """Phase 5C boundary helper: validates clinic access and REVIEWED status before finalization."""
    report, study, patient = _load_authorized_report(db, report_id, doctor_id)
    if report.status != "REVIEWED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Only REVIEWED reports can be finalized (current status: '{report.status}').",
        )
    return report, study, patient


def finalize_report(
    db: Session,
    report_id: str,
    doctor_id: str,
    payload: MedicalReportFinalizeRequest,
) -> MedicalReportResponse:
    """Generate and privately store a PDF report, then atomically mark the report FINALIZED."""
    lock = _get_report_lock(report_id)
    with lock:
        # Phase 1: Short read/validation without holding a write transaction during PDF generation
        report, study, patient = prepare_finalization_context(db, report_id, doctor_id)
        if report.pdf_storage_key:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Medical report already has a finalized PDF and cannot be overwritten.",
            )
        if report.version != payload.expected_version:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Concurrent modification detected (expected version {payload.expected_version}, "
                    f"current version {report.version}). Reload the report and retry."
                ),
            )
        if not (report.clinical_interpretation or "").strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Doctor clinical_interpretation is required before finalizing a report.",
            )

        now_iso = _utc_now_iso()
        author_name = _doctor_name(db, report.author_doctor_id)
        reviewer_name = _doctor_name(db, report.reviewed_by_doctor_id)
        finalizer_name = _doctor_name(db, doctor_id)
        ai_summary_model = _build_ai_summary(db, report)

        report_snapshot = {
            "id": report.id,
            "report_scope": report.report_scope,
            "created_at_utc": report.created_at_utc,
            "finalized_at_utc": now_iso,
            "author_doctor_name": author_name,
            "reviewed_by_doctor_name": reviewer_name,
            "reviewed_at_utc": report.reviewed_at_utc,
            "finalized_by_doctor_name": finalizer_name,
            "clinical_interpretation": report.clinical_interpretation,
            "recommendations": report.recommendations,
            "doctor_notes": report.doctor_notes,
        }
        patient_snapshot = {
            "patient_code": patient.patient_code,
            "full_name": patient.full_name,
            "date_of_birth": patient.date_of_birth,
            "sex": patient.sex,
        }
        study_snapshot = {
            "record_label": study.record_label,
            "original_filename": study.original_filename,
            "source_format": study.source_format,
            "sampling_rate_hz": study.sampling_rate_hz,
            "num_samples": study.num_samples,
        }
        ai_snapshot = ai_summary_model.model_dump() if ai_summary_model is not None else None
        clinic_id = study.clinic_id
        study_id = study.id
        # End read transaction before CPU/storage I/O
        db.rollback()

        # Phase 2: Render PDF and store privately outside DB transaction (unique per attempt)
        storage = get_storage_backend()
        attempt_id = uuid.uuid4().hex[:12]
        pdf_key = build_storage_key(clinic_id, study_id, f"report_{report_id}_{attempt_id}.pdf")
        try:
            pdf_bytes = generate_medical_report_pdf(
                report_data=report_snapshot,
                patient_data=patient_snapshot,
                study_data=study_snapshot,
                ai_summary=ai_snapshot,
            )
            pdf_checksum = hashlib.sha256(pdf_bytes).hexdigest()
            storage.put_bytes(pdf_key, pdf_bytes, content_type="application/pdf")
        except Exception as exc:
            try:
                storage.delete(pdf_key)
            except Exception as cleanup_exc:
                logger.warning(
                    "Failed to clean up PDF artifact %s after generation/storage error: %s",
                    pdf_key,
                    cleanup_exc,
                )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to generate or store report PDF: {exc}",
            )

        # Phase 3: Atomically mark FINALIZED in DB
        try:
            fresh_report = db.execute(
                select(MedicalReport).where(MedicalReport.id == report_id)
            ).scalar_one()
            if fresh_report.status != "REVIEWED" or fresh_report.pdf_storage_key:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Medical report was already finalized concurrently.",
                )
            if fresh_report.version != payload.expected_version:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Concurrent modification detected while finalizing report.",
                )

            fresh_report.status = "FINALIZED"
            fresh_report.pdf_storage_key = pdf_key
            fresh_report.pdf_checksum_sha256 = pdf_checksum
            fresh_report.pdf_generated_at_utc = now_iso
            fresh_report.finalized_by_doctor_id = doctor_id
            fresh_report.finalized_at_utc = now_iso
            fresh_report.updated_at_utc = now_iso

            _audit(
                db,
                "REPORT_FINALIZED",
                doctor_id,
                fresh_report.id,
                f"Finalized medical report {fresh_report.id} with PDF checksum {pdf_checksum[:12]}",
            )
            db.commit()
            db.refresh(fresh_report)
            return _report_to_response(db, fresh_report)
        except HTTPException:
            db.rollback()
            try:
                storage.delete(pdf_key)
            except Exception as cleanup_exc:
                logger.warning("Failed to clean up PDF artifact %s: %s", pdf_key, cleanup_exc)
            raise
        except StaleDataError:
            db.rollback()
            try:
                storage.delete(pdf_key)
            except Exception as cleanup_exc:
                logger.warning("Failed to clean up PDF artifact %s: %s", pdf_key, cleanup_exc)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Concurrent modification detected while finalizing report.",
            )
        except Exception:
            db.rollback()
            try:
                storage.delete(pdf_key)
            except Exception as cleanup_exc:
                logger.warning("Failed to clean up PDF artifact %s: %s", pdf_key, cleanup_exc)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to persist finalized medical report.",
            )


def download_report_pdf(
    db: Session,
    report_id: str,
    doctor_id: str,
) -> tuple[MedicalReport, bytes]:
    """Verify clinic authorization, FINALIZED status, and SHA-256 integrity, then return PDF bytes."""
    report, _, _ = _load_authorized_report(db, report_id, doctor_id)
    if report.status != "FINALIZED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"PDF download is only available for FINALIZED reports (current status: '{report.status}').",
        )
    if not report.pdf_storage_key or not report.pdf_checksum_sha256:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Finalized report PDF metadata is missing.",
        )

    storage = get_storage_backend()
    try:
        pdf_bytes = storage.get_bytes(report.pdf_storage_key)
    except FileNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Finalized report PDF artifact was not found in private storage.",
        )

    actual_checksum = hashlib.sha256(pdf_bytes).hexdigest()
    if actual_checksum != report.pdf_checksum_sha256:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Stored report PDF failed SHA-256 integrity verification.",
        )

    _audit(
        db,
        "REPORT_PDF_DOWNLOADED",
        doctor_id,
        report.id,
        f"Downloaded finalized PDF for medical report {report.id}",
    )
    db.commit()
    return report, pdf_bytes
