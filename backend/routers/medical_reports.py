"""Medical Report Review Lifecycle Routes (Phase 5B)."""

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, Depends, status
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.schemas import (
    MedicalReportCreateRequest,
    MedicalReportResponse,
    MedicalReportUpdateRequest,
)
from backend.security.authorization import get_current_doctor
from backend.services import report_service

router = APIRouter(tags=["Medical Reports"])


@router.post(
    "/analyses/{analysis_id}/reports",
    response_model=MedicalReportResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_draft_report_route(
    analysis_id: str,
    payload: Optional[MedicalReportCreateRequest] = Body(default=None),
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """Create a DRAFT medical report linked to a COMPLETED AI analysis."""
    req = payload or MedicalReportCreateRequest()
    return report_service.create_draft_report(db, analysis_id, current_doctor["id"], req)


@router.get("/patients/{patient_id}/reports", response_model=List[MedicalReportResponse])
def list_patient_reports_route(
    patient_id: str,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """List persisted medical reports for an authorized clinic patient."""
    return report_service.list_patient_reports(db, patient_id, current_doctor["id"])


@router.get("/studies/{study_id}/reports", response_model=List[MedicalReportResponse])
def list_study_reports_route(
    study_id: str,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """List persisted medical reports for an authorized ECG study."""
    return report_service.list_study_reports(db, study_id, current_doctor["id"])


@router.get("/reports/{report_id}", response_model=MedicalReportResponse)
def get_report_route(
    report_id: str,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """Retrieve a persisted medical report with separated AI summary and doctor interpretation."""
    return report_service.get_report_detail(db, report_id, current_doctor["id"])


@router.patch("/reports/{report_id}", response_model=MedicalReportResponse)
def update_report_route(
    report_id: str,
    payload: MedicalReportUpdateRequest,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """Update permitted draft fields or transition DRAFT -> REVIEWED with optimistic concurrency."""
    return report_service.update_report(db, report_id, current_doctor["id"], payload)
