"""Persistent AI Analysis & Grad-CAM retrieval routes (Phase 4B)."""

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, Depends, status
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.schemas import (
    AnalysisExplanationResponse,
    AnalysisResponse,
    AnalysisRunRequest,
    StudyWaveformResponse,
)
from backend.security.authorization import get_current_doctor
from backend.services import analysis_service

router = APIRouter(tags=["Analyses"])


@router.get("/studies/{study_id}/waveform", response_model=StudyWaveformResponse)
def get_study_waveform_route(
    study_id: str,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """Return the normalized 12-lead ECG waveform for an authorized AI-analyzable study."""
    return analysis_service.get_study_waveform(db, study_id, current_doctor["id"])


@router.post(
    "/studies/{study_id}/analyses",
    response_model=AnalysisResponse,
    status_code=status.HTTP_201_CREATED,
)
def run_study_analysis_route(
    study_id: str,
    payload: Optional[AnalysisRunRequest] = Body(default=None),
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """Run or reuse a persistent AI analysis and Grad-CAM explanation for an ECG study."""
    req = payload or AnalysisRunRequest()
    return analysis_service.run_study_analysis(
        db=db,
        study_id=study_id,
        doctor_id=current_doctor["id"],
        idempotency_key=req.idempotency_key,
        force_new=req.force_new,
    )


@router.get("/studies/{study_id}/analyses", response_model=List[AnalysisResponse])
def list_study_analyses_route(
    study_id: str,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """List persistent AI analyses for an authorized ECG study."""
    return analysis_service.list_study_analyses(db, study_id, current_doctor["id"])


@router.get("/patients/{patient_id}/analyses", response_model=List[AnalysisResponse])
def list_patient_analyses_route(
    patient_id: str,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """List persistent AI analyses across all studies for an authorized clinic patient."""
    return analysis_service.list_patient_analyses(db, patient_id, current_doctor["id"])


@router.get("/analyses/{analysis_id}", response_model=AnalysisResponse)
def get_analysis_route(
    analysis_id: str,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """Retrieve a saved AI analysis without rerunning inference."""
    return analysis_service.get_analysis_detail(db, analysis_id, current_doctor["id"])


@router.get("/analyses/{analysis_id}/explanation", response_model=AnalysisExplanationResponse)
def get_analysis_explanation_route(
    analysis_id: str,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """Retrieve the saved Grad-CAM explanation for a completed AI analysis."""
    return analysis_service.get_analysis_explanation(db, analysis_id, current_doctor["id"])
