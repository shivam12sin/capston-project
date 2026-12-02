"""Clinic-scoped patient management routes."""

from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.schemas import (
    PatientCreateRequest,
    PatientListResponse,
    PatientResponse,
    PatientUpdateRequest,
)
from backend.security.authorization import get_current_doctor
from backend.services import patient_service

router = APIRouter(tags=["Patients"])


@router.post(
    "/clinics/{clinic_id}/patients",
    response_model=PatientResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_patient_route(
    clinic_id: str,
    body: PatientCreateRequest,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """Register a patient within an authorized clinic."""
    return patient_service.register_patient(
        db,
        clinic_id=clinic_id,
        doctor_id=current_doctor["id"],
        patient_code=body.patient_code,
        full_name=body.full_name,
        date_of_birth=body.date_of_birth,
        sex=body.sex,
        notes=body.notes,
    )


@router.get("/clinics/{clinic_id}/patients", response_model=PatientListResponse)
def list_clinic_patients_route(
    clinic_id: str,
    q: Optional[str] = Query(None, max_length=120),
    include_archived: bool = Query(False),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """List, search, filter, and paginate patients strictly within an authorized clinic."""
    return patient_service.list_clinic_patients(
        db,
        clinic_id=clinic_id,
        doctor_id=current_doctor["id"],
        q=q,
        include_archived=include_archived,
        page=page,
        page_size=page_size,
    )


@router.get("/patients/{patient_id}", response_model=PatientResponse)
def get_patient_route(
    patient_id: str,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """Retrieve a patient profile (requires active membership in the patient's clinic)."""
    return patient_service.get_patient_profile(db, patient_id, current_doctor["id"])


@router.patch("/patients/{patient_id}", response_model=PatientResponse)
def update_patient_route(
    patient_id: str,
    body: PatientUpdateRequest,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """Update patient demographics or administrative notes (clinic membership required)."""
    return patient_service.update_patient_profile(
        db,
        patient_id=patient_id,
        doctor_id=current_doctor["id"],
        full_name=body.full_name,
        date_of_birth=body.date_of_birth,
        sex=body.sex,
        notes=body.notes,
    )


@router.post("/patients/{patient_id}/archive", response_model=PatientResponse)
def archive_patient_route(
    patient_id: str,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """Soft-archive a patient record (OWNER or ADMIN required)."""
    return patient_service.archive_patient(db, patient_id, current_doctor["id"])
