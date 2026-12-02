"""
Phase 5B Tests: Secure Medical Report APIs, Lifecycle (DRAFT -> REVIEWED),
Optimistic Concurrency (HTTP 409), Relationship Validation, IDOR & Revocation,
and Audit Events.
"""

import io
import json
import zipfile

from fastapi.testclient import TestClient
import numpy as np
import pytest
from sqlalchemy import select
from sqlalchemy.orm.exc import StaleDataError
import wfdb

from backend.app import app
from backend.database import get_session_factory, init_db
from backend.models.audit import AuditEvent
from backend.models.prediction import Prediction
from backend.models.report import MedicalReport
from backend.security.rate_limit import auth_rate_limiter
from backend.services.ecg_ingestion import CANONICAL_LEADS
from ml.security.encryption import generate_key_b64


@pytest.fixture(autouse=True)
def isolated_phase5b_env(tmp_path, monkeypatch):
    db_file = tmp_path / "phase5b.db"
    storage_dir = tmp_path / "private_storage"
    monkeypatch.setenv("SQLITE_DB_PATH", str(db_file))
    monkeypatch.setenv("PRIVATE_STORAGE_DIR", str(storage_dir))
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("AES_KEY_B64", generate_key_b64())
    monkeypatch.setenv("AUTH_RATE_LIMIT_MAX", "200")
    auth_rate_limiter.reset()
    init_db(str(db_file))
    yield db_file, storage_dir
    auth_rate_limiter.reset()


def _register_doctor_with_patient(email: str = "doc5b@clinic.test", clinic_name: str = "Phase 5B Clinic"):
    c = TestClient(app)
    reg = c.post(
        "/auth/register",
        json={
            "email": email,
            "full_name": f"Dr. {email.split('@')[0]}",
            "specialty": "Cardiology",
            "password": "StudyPass123",
            "confirm_password": "StudyPass123",
        },
    )
    assert reg.status_code == 201
    headers = {"X-CSRF-Token": c.cookies.get("ecg_csrf")}
    doctor = reg.json()["doctor"]
    clinic_id = c.post("/clinics", headers=headers, json={"name": clinic_name}).json()["id"]
    patient_id = c.post(
        f"/clinics/{clinic_id}/patients",
        headers=headers,
        json={"patient_code": "P-5B-001", "full_name": "Phase 5B Patient"},
    ).json()["id"]
    return c, doctor, clinic_id, patient_id, headers


def _create_completed_analysis(client: TestClient, patient_id: str, headers: dict, tmp_path) -> tuple[dict, dict]:
    t = np.linspace(0, 10, 1000, endpoint=False)
    sig = np.column_stack([0.6 * np.sin(2 * np.pi * (1.2 + 0.05 * i) * t) for i in range(12)]).astype(
        np.float64
    )
    wfdb.wrsamp(
        "rec_5b",
        fs=100,
        units=["mV"] * 12,
        sig_name=CANONICAL_LEADS,
        p_signal=sig,
        fmt=["16"] * 12,
        write_dir=str(tmp_path),
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.write(tmp_path / "rec_5b.hea", arcname="rec_5b.hea")
        zf.write(tmp_path / "rec_5b.dat", arcname="rec_5b.dat")

    up = client.post(
        f"/patients/{patient_id}/studies/upload",
        headers=headers,
        files={"file": ("rec_5b.zip", buf.getvalue(), "application/zip")},
        data={"record_label": "5B ECG"},
    )
    assert up.status_code == 201
    study = up.json()

    ana = client.post(f"/studies/{study['id']}/analyses", headers=headers, json={})
    assert ana.status_code == 201
    return study, ana.json()


def test_draft_creation_retrieval_and_separated_ai_summary(tmp_path):
    client, doctor, clinic_id, patient_id, headers = _register_doctor_with_patient()
    study, analysis = _create_completed_analysis(client, patient_id, headers, tmp_path)

    resp = client.post(
        f"/analyses/{analysis['id']}/reports",
        headers=headers,
        json={
            "report_scope": "full_explainable",
            "clinical_interpretation": "Initial clinician impression.",
            "recommendations": "Correlate clinically.",
            "doctor_notes": "Baseline tracing.",
        },
    )
    assert resp.status_code == 201, resp.text
    rep = resp.json()

    assert rep["status"] == "DRAFT"
    assert rep["version"] == 1
    assert rep["author_doctor_id"] == doctor["id"]
    assert rep["study_id"] == study["id"]
    assert rep["patient_id"] == patient_id
    assert rep["clinic_id"] == clinic_id
    assert rep["prediction_id"] == analysis["id"]
    assert rep["clinical_interpretation"] == "Initial clinician impression."
    assert rep["ai_analysis_summary"]["analysis_id"] == analysis["id"]
    assert rep["ai_analysis_summary"]["predicted_class"] == analysis["predicted_class"]
    assert "not a definitive clinical diagnosis" in rep["ai_analysis_summary"]["disclaimer"].lower()
    assert "pdf_storage_key" not in json.dumps(rep)

    assert len(client.get(f"/patients/{patient_id}/reports").json()) == 1
    assert len(client.get(f"/studies/{study['id']}/reports").json()) == 1
    assert client.get(f"/reports/{rep['id']}").json()["id"] == rep["id"]


def test_reject_non_completed_analysis_and_mismatched_relationships(tmp_path):
    client, doctor, clinic_id, patient_id, headers = _register_doctor_with_patient()
    study, analysis = _create_completed_analysis(client, patient_id, headers, tmp_path)

    # Bad explanation_id rejected
    bad_exp = client.post(
        f"/analyses/{analysis['id']}/reports",
        headers=headers,
        json={"explanation_id": "exp_does_not_exist"},
    )
    assert bad_exp.status_code == 400

    # PROCESSING and FAILED analyses rejected
    with get_session_factory()() as db:
        db.add(
            Prediction(
                id="ana_proc_5b",
                study_id=study["id"],
                patient_id=patient_id,
                clinic_id=clinic_id,
                requested_by_doctor_id=doctor["id"],
                status="PROCESSING",
            )
        )
        db.commit()

    assert (
        client.post("/analyses/ana_proc_5b/reports", headers=headers, json={}).status_code == 400
    )

    with get_session_factory()() as db:
        row = db.execute(select(Prediction).where(Prediction.id == "ana_proc_5b")).scalar_one()
        row.status = "FAILED"
        db.commit()

    assert (
        client.post("/analyses/ana_proc_5b/reports", headers=headers, json={}).status_code == 400
    )


def test_draft_edit_explicit_review_transition_and_audit_events(tmp_path):
    client, doctor, _, patient_id, headers = _register_doctor_with_patient()
    _, analysis = _create_completed_analysis(client, patient_id, headers, tmp_path)

    rep = client.post(f"/analyses/{analysis['id']}/reports", headers=headers, json={}).json()
    assert rep["version"] == 1

    # Direct DRAFT -> FINALIZED rejected
    assert (
        client.patch(
            f"/reports/{rep['id']}",
            headers=headers,
            json={"expected_version": 1, "target_status": "FINALIZED"},
        ).status_code
        == 400
    )

    # Review without attestation rejected
    assert (
        client.patch(
            f"/reports/{rep['id']}",
            headers=headers,
            json={
                "expected_version": 1,
                "clinical_interpretation": "Confirmed sinus rhythm.",
                "target_status": "REVIEWED",
                "review_attestation": False,
            },
        ).status_code
        == 400
    )

    # Valid draft update
    upd = client.patch(
        f"/reports/{rep['id']}",
        headers=headers,
        json={
            "expected_version": 1,
            "clinical_interpretation": "Borderline conduction delay; correlate clinically.",
            "recommendations": "Repeat ECG in 4 weeks.",
        },
    )
    assert upd.status_code == 200
    assert upd.json()["version"] == 2
    assert upd.json()["status"] == "DRAFT"

    # Explicit DRAFT -> REVIEWED transition
    rev = client.patch(
        f"/reports/{rep['id']}",
        headers=headers,
        json={
            "expected_version": 2,
            "target_status": "REVIEWED",
            "review_attestation": True,
        },
    )
    assert rev.status_code == 200
    rev_data = rev.json()
    assert rev_data["status"] == "REVIEWED"
    assert rev_data["version"] == 3
    assert rev_data["reviewed_by_doctor_id"] == doctor["id"]
    assert rev_data["reviewed_at_utc"] is not None

    # Invalid REVIEWED -> DRAFT transition rejected
    assert (
        client.patch(
            f"/reports/{rep['id']}",
            headers=headers,
            json={"expected_version": 3, "target_status": "DRAFT"},
        ).status_code
        == 400
    )

    with get_session_factory()() as db:
        events = [
            e.event_type
            for e in db.execute(
                select(AuditEvent).where(AuditEvent.report_id == rep["id"])
            )
            .scalars()
            .all()
        ]
        assert {"REPORT_DRAFT_CREATED", "REPORT_UPDATED", "REPORT_REVIEWED"}.issubset(set(events))


def test_finalized_immutability_and_optimistic_concurrency_conflict(tmp_path, monkeypatch):
    client, _, _, patient_id, headers = _register_doctor_with_patient()
    _, analysis = _create_completed_analysis(client, patient_id, headers, tmp_path)

    rep = client.post(
        f"/analyses/{analysis['id']}/reports",
        headers=headers,
        json={"clinical_interpretation": "V1 interpretation"},
    ).json()

    # Update advances version 1 -> 2
    upd = client.patch(
        f"/reports/{rep['id']}",
        headers=headers,
        json={"expected_version": 1, "clinical_interpretation": "V2 interpretation"},
    )
    assert upd.status_code == 200

    # Stale expected_version=1 returns HTTP 409 and preserves V2
    conflict = client.patch(
        f"/reports/{rep['id']}",
        headers=headers,
        json={"expected_version": 1, "clinical_interpretation": "Stale overwrite"},
    )
    assert conflict.status_code == 409
    assert client.get(f"/reports/{rep['id']}").json()["clinical_interpretation"] == "V2 interpretation"

    # Simulated mapper StaleDataError during commit also maps to HTTP 409
    from sqlalchemy.orm import Session as SASession

    def raise_stale(self):
        raise StaleDataError("Simulated concurrent update")

    with monkeypatch.context() as m:
        m.setattr(SASession, "commit", raise_stale)
        stale_resp = client.patch(
            f"/reports/{rep['id']}",
            headers=headers,
            json={"expected_version": 2, "doctor_notes": "Race"},
        )
        assert stale_resp.status_code == 409

    # Mark FINALIZED directly in DB -> edits rejected with HTTP 409
    with get_session_factory()() as db:
        row = db.execute(select(MedicalReport).where(MedicalReport.id == rep["id"])).scalar_one()
        row.status = "FINALIZED"
        db.commit()

    imm = client.patch(
        f"/reports/{rep['id']}",
        headers=headers,
        json={"expected_version": 3, "clinical_interpretation": "Post-final edit"},
    )
    assert imm.status_code == 409


def test_cross_clinic_idor_unauthenticated_and_membership_revocation(tmp_path):
    doc1, _, clinic1, patient1, h1 = _register_doctor_with_patient("owner5b@clinic.test", "Clinic 5B-1")
    doc2, doc2_info, _, _, h2 = _register_doctor_with_patient("peer5b@clinic.test", "Clinic 5B-2")
    study, analysis = _create_completed_analysis(doc1, patient1, h1, tmp_path)

    rep = doc1.post(
        f"/analyses/{analysis['id']}/reports",
        headers=h1,
        json={"clinical_interpretation": "Clinic 1 draft"},
    ).json()

    # Unauthenticated rejected
    anon = TestClient(app)
    assert anon.post(f"/analyses/{analysis['id']}/reports", json={}).status_code == 401
    assert anon.get(f"/reports/{rep['id']}").status_code == 401

    # Cross-clinic doctor denied on all endpoints
    assert doc2.post(f"/analyses/{analysis['id']}/reports", headers=h2, json={}).status_code == 403
    assert doc2.get(f"/patients/{patient1}/reports").status_code == 403
    assert doc2.get(f"/studies/{study['id']}/reports").status_code == 403
    assert doc2.get(f"/reports/{rep['id']}").status_code == 403
    assert (
        doc2.patch(
            f"/reports/{rep['id']}",
            headers=h2,
            json={"expected_version": 1, "doctor_notes": "IDOR"},
        ).status_code
        == 403
    )

    # Grant Clinic 1 membership -> doc2 can read and review
    assert (
        doc1.post(
            f"/clinics/{clinic1}/members",
            headers=h1,
            json={"email": doc2_info["email"], "role": "DOCTOR"},
        ).status_code
        == 201
    )
    assert doc2.get(f"/reports/{rep['id']}").status_code == 200

    # Revoke membership -> doc2 immediately loses report access
    assert doc1.delete(f"/clinics/{clinic1}/members/{doc2_info['id']}", headers=h1).status_code == 200
    assert doc2.get(f"/reports/{rep['id']}").status_code == 403
    assert doc2.get(f"/patients/{patient1}/reports").status_code == 403
    assert doc2.get(f"/studies/{study['id']}/reports").status_code == 403
    assert (
        doc2.patch(
            f"/reports/{rep['id']}",
            headers=h2,
            json={"expected_version": 1, "doctor_notes": "Revoked"},
        ).status_code
        == 403
    )


def test_editing_reviewed_report_invalidates_review_and_returns_to_draft(tmp_path):
    client, _, _, patient_id, headers = _register_doctor_with_patient()
    _, analysis = _create_completed_analysis(client, patient_id, headers, tmp_path)

    draft = client.post(
        f"/analyses/{analysis['id']}/reports",
        headers=headers,
        json={"clinical_interpretation": "Initial interpretation."},
    ).json()
    reviewed = client.patch(
        f"/reports/{draft['id']}",
        headers=headers,
        json={"expected_version": draft["version"], "target_status": "REVIEWED", "review_attestation": True},
    ).json()
    assert reviewed["status"] == "REVIEWED"
    assert reviewed["reviewed_by_doctor_id"] is not None

    # Edit content on REVIEWED report without re-attesting -> invalidates review & returns to DRAFT
    edited = client.patch(
        f"/reports/{reviewed['id']}",
        headers=headers,
        json={"expected_version": reviewed["version"], "recommendations": "Updated recommendation."},
    )
    assert edited.status_code == 200
    edited_data = edited.json()
    assert edited_data["status"] == "DRAFT"
    assert edited_data["reviewed_by_doctor_id"] is None
    assert edited_data["reviewed_at_utc"] is None

    # Cannot finalize until re-reviewed
    assert (
        client.post(
            f"/reports/{reviewed['id']}/finalize",
            headers=headers,
            json={"expected_version": edited_data["version"]},
        ).status_code
        == 409
    )

    with get_session_factory()() as db:
        events = {
            e.event_type
            for e in db.execute(select(AuditEvent).where(AuditEvent.report_id == reviewed["id"]))
            .scalars()
            .all()
        }
        assert "REPORT_REVIEW_INVALIDATED" in events


def test_concurrent_report_creation_for_same_prediction_does_not_duplicate(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    client, _, _, patient_id, headers = _register_doctor_with_patient()
    _, analysis = _create_completed_analysis(client, patient_id, headers, tmp_path)

    def _create_once():
        return client.post(
            f"/analyses/{analysis['id']}/reports",
            headers=headers,
            json={"clinical_interpretation": "Concurrent creation check."},
        )

    with ThreadPoolExecutor(max_workers=3) as pool:
        responses = [f.result() for f in [pool.submit(_create_once) for _ in range(3)]]

    assert all(r.status_code == 201 for r in responses)
    ids = {r.json()["id"] for r in responses}
    assert len(ids) == 1
    assert len(client.get(f"/patients/{patient_id}/reports").json()) == 1
