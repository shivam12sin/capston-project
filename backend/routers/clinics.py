"""Clinic management and membership routes."""

from typing import Any, Dict, List

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.schemas import (
    ClinicCreateRequest,
    ClinicMemberAddRequest,
    ClinicMemberResponse,
    ClinicResponse,
    ClinicUpdateRequest,
)
from backend.security.authorization import get_current_doctor
from backend.services import clinic_service

router = APIRouter(prefix="/clinics", tags=["Clinics"])


@router.post("", response_model=ClinicResponse, status_code=status.HTTP_201_CREATED)
def create_clinic_route(
    body: ClinicCreateRequest,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """Create a new clinic; the authenticated doctor becomes OWNER."""
    return clinic_service.create_clinic(db, current_doctor["id"], body.name, body.description)


@router.get("", response_model=List[ClinicResponse])
def list_my_clinics_route(
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """List clinics where the authenticated doctor is an active member."""
    return clinic_service.list_my_clinics(db, current_doctor["id"])


@router.get("/{clinic_id}", response_model=ClinicResponse)
def get_clinic_route(
    clinic_id: str,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """Retrieve clinic details (active clinic membership required)."""
    return clinic_service.get_clinic_detail(db, clinic_id, current_doctor["id"])


@router.patch("/{clinic_id}", response_model=ClinicResponse)
def update_clinic_route(
    clinic_id: str,
    body: ClinicUpdateRequest,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """Update clinic name or description (OWNER or ADMIN required)."""
    return clinic_service.update_clinic(db, clinic_id, current_doctor["id"], body.name, body.description)


@router.get("/{clinic_id}/members", response_model=List[ClinicMemberResponse])
def list_clinic_members_route(
    clinic_id: str,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """List active members of an authorized clinic."""
    return clinic_service.list_clinic_members(db, clinic_id, current_doctor["id"])


@router.post("/{clinic_id}/members", response_model=ClinicMemberResponse, status_code=status.HTTP_201_CREATED)
def add_clinic_member_route(
    clinic_id: str,
    body: ClinicMemberAddRequest,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """Add a registered doctor to a clinic (OWNER can add ADMIN/DOCTOR; ADMIN can add DOCTOR)."""
    return clinic_service.add_clinic_member(
        db,
        clinic_id,
        current_doctor["id"],
        body.email,
        body.doctor_id,
        body.role,
    )


@router.delete("/{clinic_id}/members/{member_doctor_id}")
def remove_clinic_member_route(
    clinic_id: str,
    member_doctor_id: str,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """Remove a clinic member (OWNER cannot be removed)."""
    clinic_service.remove_clinic_member(db, clinic_id, current_doctor["id"], member_doctor_id)
    return {"status": "removed", "clinic_id": clinic_id, "doctor_id": member_doctor_id}
