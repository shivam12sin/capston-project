"""Patient management business logic with strict clinic isolation (SQLAlchemy 2.x)."""

import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.models.audit import AuditEvent
from backend.models.patient import Patient
from backend.schemas import PatientListResponse, PatientResponse
from backend.security.authorization import (
    CLINIC_ROLE_ADMIN,
    CLINIC_ROLE_OWNER,
    require_clinic_membership,
    require_patient_access,
)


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


def _patient_to_response(p: Patient) -> PatientResponse:
    return PatientResponse(
        id=p.id,
        clinic_id=p.clinic_id,
        created_by_doctor_id=p.created_by_doctor_id,
        patient_code=p.patient_code,
        full_name=p.full_name,
        date_of_birth=p.date_of_birth,
        sex=p.sex,
        notes=p.notes,
        is_archived=bool(p.is_archived),
        archived_at_utc=p.archived_at_utc,
        created_at_utc=p.created_at_utc,
        updated_at_utc=p.updated_at_utc,
    )


def register_patient(
    db: Session,
    clinic_id: str,
    doctor_id: str,
    patient_code: str,
    full_name: str,
    date_of_birth: Optional[str],
    sex: Optional[str],
    notes: Optional[str],
) -> PatientResponse:
    require_clinic_membership(clinic_id, doctor_id, db=db)

    clean_code = patient_code.strip()
    clean_name = full_name.strip()
    if not clean_code or len(clean_name) < 2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Valid patient_code and full_name (min 2 chars) are required.",
        )

    patient = Patient(
        id=str(uuid.uuid4()),
        clinic_id=clinic_id,
        created_by_doctor_id=doctor_id,
        patient_code=clean_code,
        full_name=clean_name,
        date_of_birth=date_of_birth.strip() if date_of_birth else None,
        sex=sex.strip() if sex else None,
        notes=notes.strip() if notes else None,
        is_archived=False,
        created_at_utc=_utc_now_iso(),
    )
    db.add(patient)
    try:
        _audit(db, "PATIENT_CREATED", doctor_id, f"Registered patient {patient.id} in clinic {clinic_id}")
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Patient code '{clean_code}' already exists in this clinic.",
        )
    db.refresh(patient)
    return _patient_to_response(patient)


def list_clinic_patients(
    db: Session,
    clinic_id: str,
    doctor_id: str,
    q: Optional[str] = None,
    include_archived: bool = False,
    page: int = 1,
    page_size: int = 20,
) -> PatientListResponse:
    require_clinic_membership(clinic_id, doctor_id, db=db)

    filters = [Patient.clinic_id == clinic_id]
    if not include_archived:
        filters.append(Patient.is_archived.is_(False))
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        filters.append(or_(Patient.full_name.ilike(pattern), Patient.patient_code.ilike(pattern)))

    total = db.execute(select(func.count(Patient.id)).where(*filters)).scalar_one()
    offset = (page - 1) * page_size
    rows = db.execute(
        select(Patient)
        .where(*filters)
        .order_by(Patient.created_at_utc.desc())
        .offset(offset)
        .limit(page_size)
    ).scalars().all()

    return PatientListResponse(
        items=[_patient_to_response(p) for p in rows],
        total=int(total),
        page=page,
        page_size=page_size,
        clinic_id=clinic_id,
    )


def get_patient_profile(db: Session, patient_id: str, doctor_id: str) -> PatientResponse:
    patient, _ = require_patient_access(patient_id, doctor_id, db=db)
    return _patient_to_response(patient)


def update_patient_profile(
    db: Session,
    patient_id: str,
    doctor_id: str,
    full_name: Optional[str],
    date_of_birth: Optional[str],
    sex: Optional[str],
    notes: Optional[str],
) -> PatientResponse:
    patient, _ = require_patient_access(patient_id, doctor_id, db=db)
    if patient.is_archived:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Archived patient records cannot be modified.",
        )
    if full_name is not None:
        clean = full_name.strip()
        if len(clean) < 2:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Full name must be at least 2 characters.")
        patient.full_name = clean
    if date_of_birth is not None:
        patient.date_of_birth = date_of_birth.strip() or None
    if sex is not None:
        patient.sex = sex.strip() or None
    if notes is not None:
        patient.notes = notes.strip() or None
    patient.updated_at_utc = _utc_now_iso()

    _audit(db, "PATIENT_UPDATED", doctor_id, f"Updated patient {patient.id} in clinic {patient.clinic_id}")
    db.commit()
    db.refresh(patient)
    return _patient_to_response(patient)


def archive_patient(db: Session, patient_id: str, doctor_id: str) -> PatientResponse:
    patient, _ = require_patient_access(
        patient_id, doctor_id, db=db, allowed_roles={CLINIC_ROLE_OWNER, CLINIC_ROLE_ADMIN}
    )
    if not patient.is_archived:
        now_utc = _utc_now_iso()
        patient.is_archived = True
        patient.archived_at_utc = now_utc
        patient.updated_at_utc = now_utc
        _audit(db, "PATIENT_ARCHIVED", doctor_id, f"Archived patient {patient.id} in clinic {patient.clinic_id}")
        db.commit()
        db.refresh(patient)
    return _patient_to_response(patient)
