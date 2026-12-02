"""Secure Doctor-to-Doctor Finalized Report Sharing Routes (Phase 6B)."""

from typing import Any, Dict, List

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.schemas import (
    ReportShareCreateRequest,
    ReportShareOpenResponse,
    ReportShareResponse,
    ReportShareRevokeRequest,
)
from backend.security.authorization import get_current_doctor
from backend.services import share_service

router = APIRouter(tags=["Report Shares"])


@router.post(
    "/reports/{report_id}/shares",
    response_model=ReportShareResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_report_share_route(
    report_id: str,
    payload: ReportShareCreateRequest,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """Share a FINALIZED MedicalReport with another active doctor using per-share DEK envelope encryption."""
    return share_service.create_report_share(db, report_id, current_doctor["id"], payload)


@router.get("/reports/{report_id}/shares", response_model=List[ReportShareResponse])
def list_report_shares_route(
    report_id: str,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """List shares created for a clinic's medical report."""
    return share_service.list_report_shares(db, report_id, current_doctor["id"])


@router.get("/shares/inbox", response_model=List[ReportShareResponse])
def list_inbox_shares_route(
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """List finalized report shares addressed to the authenticated recipient doctor."""
    return share_service.list_inbox_shares(db, current_doctor["id"])


@router.get("/shares/sent", response_model=List[ReportShareResponse])
def list_sent_shares_route(
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """List finalized report shares sent by the authenticated doctor."""
    return share_service.list_sent_shares(db, current_doctor["id"])


@router.post("/shares/{share_id}/open", response_model=ReportShareOpenResponse)
def open_share_route(
    share_id: str,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """Authenticate recipient, verify expiration/revocation, unwrap DEK, and decrypt report snapshot."""
    return share_service.open_share(db, share_id, current_doctor["id"])


@router.get("/shares/{share_id}/pdf")
def download_share_pdf_route(
    share_id: str,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """Decrypt the immutable PDF snapshot, verify SHA-256 checksum, and stream to authorized recipient."""
    share, pdf_bytes = share_service.download_share_pdf(db, share_id, current_doctor["id"])
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="shared_ecg_report_{share.report_id}.pdf"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.post("/shares/{share_id}/acknowledge", response_model=ReportShareResponse)
def acknowledge_share_route(
    share_id: str,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """Mark an active shared report as acknowledged by its intended recipient doctor."""
    return share_service.acknowledge_share(db, share_id, current_doctor["id"])


@router.post("/shares/{share_id}/revoke", response_model=ReportShareResponse)
def revoke_share_route(
    share_id: str,
    payload: ReportShareRevokeRequest,
    current_doctor: Dict[str, Any] = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """Revoke recipient access to a share (active sender or clinic OWNER/ADMIN)."""
    return share_service.revoke_share(db, share_id, current_doctor["id"], payload)
