"""
Idempotent local academic demonstration seeder for ECG Intelligence.

Creates a reproducible, non-destructive local demo dataset using the
existing application models, ingestion pipeline, AI inference + Grad-CAM
service, medical report lifecycle, PDF generator, and AES-256-GCM sharing
service.

Usage:
    .venv\\Scripts\\python.exe scripts\\seed_demo.py
"""

from datetime import datetime, timezone
import os
import sys
import uuid

from sqlalchemy import select

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from backend.database import get_session_factory, init_sqlalchemy_models
from backend.models.doctor import Doctor
from backend.schemas import (
    MedicalReportCreateRequest,
    MedicalReportFinalizeRequest,
    MedicalReportUpdateRequest,
    ReportShareCreateRequest,
)
from backend.security.authentication import hash_password_argon2, validate_password_strength
from backend.security.keyring import get_active_kek
from backend.services import (
    analysis_service,
    clinic_service,
    patient_service,
    report_service,
    share_service,
    study_service,
)
from ml.security.encryption import KeyConfigError

DEMO_PASSWORD = os.environ.get("DEMO_DOCTOR_PASSWORD", "DemoPass123!")

ALICE_EMAIL = "alice.demo@ecg.local"
ALICE_NAME = "Dr. Alice Carter"
CLINIC_A_NAME = "Cardiology Teaching Clinic A"

BOB_EMAIL = "bob.demo@ecg.local"
BOB_NAME = "Dr. Bob Patel"
CLINIC_B_NAME = "Consulting Cardiology Clinic B"

WFDB_SAMPLE_PATH = os.path.join(REPO_ROOT, "demo_samples", "sample_wfdb_12lead.zip")


def _get_or_create_doctor(db, email: str, full_name: str, specialty: str) -> Doctor:
    existing = db.execute(select(Doctor).where(Doctor.email == email)).scalar_one_or_none()
    if existing is not None:
        return existing
    validate_password_strength(DEMO_PASSWORD)
    doc = Doctor(
        id=str(uuid.uuid4()),
        email=email,
        full_name=full_name,
        specialty=specialty,
        password_hash=hash_password_argon2(DEMO_PASSWORD),
        status="active",
        created_at_utc=datetime.now(timezone.utc).isoformat(),
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc


def _get_or_create_clinic(db, doctor_id: str, name: str, description: str):
    clinics = clinic_service.list_my_clinics(db, doctor_id)
    for c in clinics:
        if c.name == name:
            return c
    return clinic_service.create_clinic(
        db=db,
        doctor_id=doctor_id,
        name=name,
        description=description,
    )


def _get_or_create_patient(
    db,
    clinic_id: str,
    doctor_id: str,
    patient_code: str,
    full_name: str,
    date_of_birth: str,
    sex: str,
    notes: str,
):
    res = patient_service.list_clinic_patients(
        db, clinic_id, doctor_id, q=patient_code, include_archived=True, page_size=50
    )
    for p in res.items:
        if p.patient_code == patient_code:
            return p
    return patient_service.register_patient(
        db=db,
        clinic_id=clinic_id,
        doctor_id=doctor_id,
        patient_code=patient_code,
        full_name=full_name,
        date_of_birth=date_of_birth,
        sex=sex,
        notes=notes,
    )


def main() -> int:
    try:
        get_active_kek()
    except KeyConfigError as exc:
        print(
            "ERROR: Encryption key not configured. Set AES_KEY_B64 in .env before running the seeder.\n"
            f"Details: {exc}",
            file=sys.stderr,
        )
        return 1

    if not os.path.isfile(WFDB_SAMPLE_PATH):
        print(f"ERROR: Missing demo sample file: {WFDB_SAMPLE_PATH}", file=sys.stderr)
        return 1

    init_sqlalchemy_models()
    SessionLocal = get_session_factory()

    with SessionLocal() as db:
        alice = _get_or_create_doctor(db, ALICE_EMAIL, ALICE_NAME, "Cardiology")
        bob = _get_or_create_doctor(db, BOB_EMAIL, BOB_NAME, "Electrophysiology")

        clinic_a = _get_or_create_clinic(
            db,
            alice.id,
            CLINIC_A_NAME,
            "Primary academic demonstration clinic (Sender).",
        )
        clinic_b = _get_or_create_clinic(
            db,
            bob.id,
            CLINIC_B_NAME,
            "Consulting academic demonstration clinic (Recipient).",
        )

        pat_001 = _get_or_create_patient(
            db,
            clinic_id=clinic_a.id,
            doctor_id=alice.id,
            patient_code="DEMO-PAT-001",
            full_name="Alex Mercer",
            date_of_birth="1968-04-12",
            sex="Male",
            notes="Synthetic academic demonstration patient (pre-seeded finalized report & share).",
        )
        pat_002 = _get_or_create_patient(
            db,
            clinic_id=clinic_a.id,
            doctor_id=alice.id,
            patient_code="DEMO-PAT-002",
            full_name="Maya Lin",
            date_of_birth="1975-09-23",
            sex="Female",
            notes="Synthetic academic demonstration patient (ready for live upload & analysis).",
        )

        # Seed DEMO-PAT-001 study -> AI analysis + Grad-CAM -> finalized report -> encrypted share
        studies = study_service.list_patient_studies(db, pat_001.id, alice.id)
        if studies:
            study_001 = studies[0]
        else:
            with open(WFDB_SAMPLE_PATH, "rb") as f:
                wfdb_bytes = f.read()
            study_001 = study_service.upload_patient_study(
                db=db,
                patient_id=pat_001.id,
                doctor_id=alice.id,
                filename="sample_wfdb_12lead.zip",
                raw_bytes=wfdb_bytes,
                record_label="Demo Synthetic 12-Lead WFDB",
            )

        analyses = analysis_service.list_study_analyses(db, study_001.id, alice.id)
        completed = [a for a in analyses if a.status == "COMPLETED"]
        if completed:
            analysis_001 = completed[0]
        else:
            analysis_001 = analysis_service.run_study_analysis(
                db=db,
                study_id=study_001.id,
                doctor_id=alice.id,
                idempotency_key="demo-seed-analysis-pat001",
            )

        reports = report_service.list_study_reports(db, study_001.id, alice.id)
        if reports:
            report_001 = reports[0]
        else:
            draft = report_service.create_draft_report(
                db=db,
                analysis_id=analysis_001.id,
                doctor_id=alice.id,
                payload=MedicalReportCreateRequest(
                    report_scope="full_explainable",
                ),
            )
            reviewed = report_service.update_report(
                db=db,
                report_id=draft.id,
                doctor_id=alice.id,
                payload=MedicalReportUpdateRequest(
                    expected_version=draft.version,
                    clinical_interpretation=(
                        "Synthetic academic demonstration ECG waveform. Doctor-authored clinical "
                        "interpretation separated from automated AI decision-support probabilities."
                    ),
                    recommendations="For academic faculty demonstration only; correlate with clinical history.",
                    doctor_notes="Seeded via scripts/seed_demo.py using standard application services.",
                    target_status="REVIEWED",
                    review_attestation=True,
                ),
            )
            report_001 = report_service.finalize_report(
                db=db,
                report_id=reviewed.id,
                doctor_id=alice.id,
                payload=MedicalReportFinalizeRequest(expected_version=reviewed.version),
            )

        shares = share_service.list_report_shares(db, report_001.id, alice.id)
        if shares:
            share_001 = shares[0]
        else:
            share_001 = share_service.create_report_share(
                db=db,
                report_id=report_001.id,
                sender_doctor_id=alice.id,
                payload=ReportShareCreateRequest(
                    recipient_email=BOB_EMAIL,
                    share_note="Academic demo: please review this finalized synthetic ECG report.",
                    include_pdf=True,
                    expires_in_hours=168,
                    idempotency_key="demo-seed-share-pat001-bob",
                ),
            )

    print("=" * 64)
    print("  ECG Intelligence — Academic Demo Seed Complete (Idempotent)")
    print("=" * 64)
    print(f"  Clinic A : {CLINIC_A_NAME} ({clinic_a.id})")
    print(f"  Doctor A : {ALICE_NAME} <{ALICE_EMAIL}> [OWNER]")
    print(f"  Clinic B : {CLINIC_B_NAME} ({clinic_b.id})")
    print(f"  Doctor B : {BOB_NAME} <{BOB_EMAIL}> [OWNER]")
    print(f"  Patient 1: DEMO-PAT-001 Alex Mercer ({pat_001.id})")
    print(f"    Study  : {study_001.id}")
    print(f"    AI Run : {analysis_001.id} (predicted={analysis_001.predicted_class})")
    print(f"    Report : {report_001.id} (status={report_001.status})")
    print(f"    Share  : {share_001.share_id} (status={share_001.status})")
    print(f"  Patient 2: DEMO-PAT-002 Maya Lin ({pat_002.id}) [ready for live upload]")
    print("=" * 64)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
