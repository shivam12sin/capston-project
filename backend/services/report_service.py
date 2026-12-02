"""
Medical Report Lifecycle Service (Phase 5B).

Manages doctor-authored clinical interpretation, draft creation from COMPLETED
AI analyses, explicit DRAFT -> REVIEWED transitions, optimistic concurrency
(version_id_col -> HTTP 409 on StaleDataError), strict clinic authorization,
and audit logging. PDF generation and finalization belong to Phase 5C.
"""

from datetime import datetime, timezone
import json
from typing import Dict, List, Optional
import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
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
    MedicalReportResponse,
    MedicalReportUpdateRequest,
)
from backend.security.authorization import require_clinic_membership, require_patient_access
from backend.services.analysis_service import (
    ANALYSIS_DISCLAIMER,
    _load_authorized_study,
    _prediction_to_response,
)

ALLOWED_REPORT_SCOPES = {"summary", "full_explainable"}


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
    db.commit()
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

    if payload.report_scope is not None:
        report.report_scope = _validate_scope(payload.report_scope)
    if payload.clinical_interpretation is not None:
        report.clinical_interpretation = payload.clinical_interpretation.strip()
    if payload.recommendations is not None:
        report.recommendations = payload.recommendations.strip()
    if payload.doctor_notes is not None:
        report.doctor_notes = payload.doctor_notes.strip()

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
        if report.status != "DRAFT":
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
