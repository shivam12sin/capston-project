"""Clinic and membership business logic (SQLAlchemy 2.x)."""

import secrets
import uuid
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.models.audit import AuditEvent
from backend.models.clinic import Clinic, ClinicMembership
from backend.models.doctor import Doctor
from backend.schemas import ClinicMemberResponse, ClinicResponse
from backend.security.authentication import hash_token
from backend.security.authorization import (
    CLINIC_ROLE_ADMIN,
    CLINIC_ROLE_DOCTOR,
    CLINIC_ROLE_OWNER,
    require_clinic_membership,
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


def _clinic_to_response(db: Session, clinic: Clinic, my_role: str) -> ClinicResponse:
    member_count = db.execute(
        select(func.count(ClinicMembership.id)).where(
            ClinicMembership.clinic_id == clinic.id,
            ClinicMembership.status == "active",
        )
    ).scalar_one()
    return ClinicResponse(
        id=clinic.id,
        name=clinic.name,
        description=clinic.description,
        created_by_doctor_id=clinic.created_by_doctor_id,
        my_role=my_role,
        member_count=int(member_count),
        created_at_utc=clinic.created_at_utc,
        updated_at_utc=clinic.updated_at_utc,
    )


def create_clinic(db: Session, doctor_id: str, name: str, description: Optional[str]) -> ClinicResponse:
    clean_name = name.strip()
    if len(clean_name) < 2:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Clinic name must be at least 2 characters.")

    clinic_id = str(uuid.uuid4())
    now_utc = _utc_now_iso()
    clinic = Clinic(
        id=clinic_id,
        name=clean_name,
        description=description.strip() if description else None,
        join_code_hash=hash_token(secrets.token_urlsafe(16)),
        created_by_doctor_id=doctor_id,
        created_at_utc=now_utc,
    )
    membership = ClinicMembership(
        id=str(uuid.uuid4()),
        clinic_id=clinic_id,
        doctor_id=doctor_id,
        role=CLINIC_ROLE_OWNER,
        status="active",
        joined_at_utc=now_utc,
    )
    db.add(clinic)
    db.add(membership)
    _audit(db, "CLINIC_CREATED", doctor_id, f"Created clinic {clinic_id}")
    db.commit()
    db.refresh(clinic)
    return _clinic_to_response(db, clinic, CLINIC_ROLE_OWNER)


def list_my_clinics(db: Session, doctor_id: str) -> List[ClinicResponse]:
    rows = db.execute(
        select(Clinic, ClinicMembership.role)
        .join(ClinicMembership, ClinicMembership.clinic_id == Clinic.id)
        .where(
            ClinicMembership.doctor_id == doctor_id,
            ClinicMembership.status == "active",
        )
        .order_by(Clinic.created_at_utc.desc())
    ).all()
    return [_clinic_to_response(db, clinic, role) for clinic, role in rows]


def get_clinic_detail(db: Session, clinic_id: str, doctor_id: str) -> ClinicResponse:
    membership = require_clinic_membership(clinic_id, doctor_id, db=db)
    clinic = db.execute(select(Clinic).where(Clinic.id == clinic_id)).scalar_one_or_none()
    if clinic is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Clinic not found.")
    assert membership is not None
    return _clinic_to_response(db, clinic, membership.role)


def update_clinic(
    db: Session,
    clinic_id: str,
    doctor_id: str,
    name: Optional[str],
    description: Optional[str],
) -> ClinicResponse:
    membership = require_clinic_membership(
        clinic_id, doctor_id, db=db, allowed_roles={CLINIC_ROLE_OWNER, CLINIC_ROLE_ADMIN}
    )
    clinic = db.execute(select(Clinic).where(Clinic.id == clinic_id)).scalar_one_or_none()
    if clinic is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Clinic not found.")

    if name is not None:
        clean = name.strip()
        if len(clean) < 2:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Clinic name must be at least 2 characters.")
        clinic.name = clean
    if description is not None:
        clinic.description = description.strip() or None
    clinic.updated_at_utc = _utc_now_iso()

    _audit(db, "CLINIC_UPDATED", doctor_id, f"Updated clinic {clinic_id}")
    db.commit()
    db.refresh(clinic)
    assert membership is not None
    return _clinic_to_response(db, clinic, membership.role)


def list_clinic_members(db: Session, clinic_id: str, doctor_id: str) -> List[ClinicMemberResponse]:
    require_clinic_membership(clinic_id, doctor_id, db=db)
    rows = db.execute(
        select(ClinicMembership, Doctor)
        .join(Doctor, Doctor.id == ClinicMembership.doctor_id)
        .where(
            ClinicMembership.clinic_id == clinic_id,
            ClinicMembership.status == "active",
        )
        .order_by(ClinicMembership.joined_at_utc.asc())
    ).all()
    return [
        ClinicMemberResponse(
            membership_id=m.id,
            clinic_id=m.clinic_id,
            doctor_id=d.id,
            full_name=d.full_name,
            email=d.email,
            specialty=d.specialty,
            role=m.role,
            status=m.status,
            joined_at_utc=m.joined_at_utc,
        )
        for m, d in rows
    ]


def add_clinic_member(
    db: Session,
    clinic_id: str,
    actor_doctor_id: str,
    target_email: Optional[str],
    target_doctor_id: Optional[str],
    role: str,
) -> ClinicMemberResponse:
    actor_membership = require_clinic_membership(
        clinic_id, actor_doctor_id, db=db, allowed_roles={CLINIC_ROLE_OWNER, CLINIC_ROLE_ADMIN}
    )
    assert actor_membership is not None

    norm_role = role.strip().upper()
    if norm_role not in {CLINIC_ROLE_ADMIN, CLINIC_ROLE_DOCTOR}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New members can only be assigned ADMIN or DOCTOR role.",
        )
    if actor_membership.role == CLINIC_ROLE_ADMIN and norm_role != CLINIC_ROLE_DOCTOR:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the clinic OWNER can add ADMIN members.",
        )

    if target_doctor_id:
        target_doc = db.execute(select(Doctor).where(Doctor.id == target_doctor_id)).scalar_one_or_none()
    elif target_email:
        target_doc = db.execute(
            select(Doctor).where(Doctor.email == target_email.strip().lower())
        ).scalar_one_or_none()
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide either target doctor email or doctor_id.",
        )

    if target_doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target registered doctor not found.")

    existing = db.execute(
        select(ClinicMembership).where(
            ClinicMembership.clinic_id == clinic_id,
            ClinicMembership.doctor_id == target_doc.id,
        )
    ).scalar_one_or_none()
    if existing is not None:
        if existing.status == "active":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Doctor is already an active member of this clinic.",
            )
        existing.status = "active"
        existing.role = norm_role
        existing.joined_at_utc = _utc_now_iso()
        membership = existing
    else:
        membership = ClinicMembership(
            id=str(uuid.uuid4()),
            clinic_id=clinic_id,
            doctor_id=target_doc.id,
            role=norm_role,
            status="active",
            joined_at_utc=_utc_now_iso(),
        )
        db.add(membership)

    try:
        _audit(
            db,
            "CLINIC_MEMBER_ADDED",
            actor_doctor_id,
            f"Added doctor {target_doc.id} as {norm_role} in clinic {clinic_id}",
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Membership already exists.")

    return ClinicMemberResponse(
        membership_id=membership.id,
        clinic_id=membership.clinic_id,
        doctor_id=target_doc.id,
        full_name=target_doc.full_name,
        email=target_doc.email,
        specialty=target_doc.specialty,
        role=membership.role,
        status=membership.status,
        joined_at_utc=membership.joined_at_utc,
    )


def remove_clinic_member(
    db: Session,
    clinic_id: str,
    actor_doctor_id: str,
    member_doctor_id: str,
) -> None:
    actor_membership = require_clinic_membership(
        clinic_id, actor_doctor_id, db=db, allowed_roles={CLINIC_ROLE_OWNER, CLINIC_ROLE_ADMIN}
    )
    assert actor_membership is not None

    target_membership = db.execute(
        select(ClinicMembership).where(
            ClinicMembership.clinic_id == clinic_id,
            ClinicMembership.doctor_id == member_doctor_id,
            ClinicMembership.status == "active",
        )
    ).scalar_one_or_none()
    if target_membership is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active clinic member not found.")

    if target_membership.role == CLINIC_ROLE_OWNER:
        _audit(
            db,
            "ACCESS_DENIED",
            actor_doctor_id,
            f"Blocked attempt to remove clinic OWNER {member_doctor_id} from clinic {clinic_id}",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot remove the clinic OWNER.",
        )

    if actor_membership.role == CLINIC_ROLE_ADMIN and target_membership.role != CLINIC_ROLE_DOCTOR:
        _audit(
            db,
            "ACCESS_DENIED",
            actor_doctor_id,
            f"ADMIN {actor_doctor_id} denied removing {target_membership.role} {member_doctor_id} in clinic {clinic_id}",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the clinic OWNER can remove ADMIN members.",
        )

    db.delete(target_membership)
    _audit(
        db,
        "CLINIC_MEMBER_REMOVED",
        actor_doctor_id,
        f"Removed member {member_doctor_id} from clinic {clinic_id}",
    )
    db.commit()
