"""ECG Study upload, listing, metadata, and private download routes (Phase 4A)."""

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile, status
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.schemas import ECGStudyResponse
from backend.security.authorization import get_current_doctor
from backend.services import study_service

router = APIRouter(tags=["Studies"])


@router.post(
    "/patients/{patient_id}/studies/upload",
    response_model=ECGStudyResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_patient_study_route(
    patient_id: str,
    file: UploadFile = File(...),
    secondary_file: Optional[UploadFile] = File(None),
    record_label: Optional[str] = Form(None),
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """Upload, validate, normalize, and privately store an ECG recording or PDF report."""
    primary_bytes = await file.read()
    sec_bytes = await secondary_file.read() if secondary_file is not None else None
    sec_name = secondary_file.filename if secondary_file is not None else None

    return study_service.upload_patient_study(
        db=db,
        patient_id=patient_id,
        doctor_id=current_doctor["id"],
        filename=file.filename or "upload.bin",
        raw_bytes=primary_bytes,
        secondary_filename=sec_name,
        secondary_bytes=sec_bytes,
        record_label=record_label,
    )


@router.get("/patients/{patient_id}/studies", response_model=List[ECGStudyResponse])
def list_patient_studies_route(
    patient_id: str,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """List ECG studies belonging to an authorized clinic patient."""
    return study_service.list_patient_studies(db, patient_id, current_doctor["id"])


@router.get("/studies/{study_id}", response_model=ECGStudyResponse)
def get_study_detail_route(
    study_id: str,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """Retrieve metadata and validation status for an ECG study."""
    return study_service.get_study_detail(db, study_id, current_doctor["id"])


@router.get("/studies/{study_id}/download")
def download_study_route(
    study_id: str,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """Stream the original uploaded ECG file or PDF report to an authorized clinic doctor."""
    study, data = study_service.download_study_original(db, study_id, current_doctor["id"])
    disposition = "inline" if study.source_format == "pdf" else "attachment"
    return Response(
        content=data,
        media_type=study.content_type,
        headers={
            "Content-Disposition": f'{disposition}; filename="{study.original_filename}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )
