"""
Phase 5C Tests: Server-Side ReportLab PDF Generation, Private Storage,
Finalization Workflow, Failure Cleanup, Concurrency, Checksum Integrity,
Authorized PDF Downloads, and Audit Events.
"""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
import zipfile

from fastapi.testclient import TestClient
import numpy as np
import pytest
from sqlalchemy import select
import wfdb

from backend.app import app
from backend.database import get_session_factory, init_db
from backend.models.audit import AuditEvent
from backend.models.report import MedicalReport
from backend.security.rate_limit import auth_rate_limiter
from backend.services.ecg_ingestion import CANONICAL_LEADS
from backend.services.model_service import model_service
from backend.services.pdf_report_service import generate_medical_report_pdf
from backend.storage.private_storage import LocalPrivateStorage
from ml.security.encryption import generate_key_b64


@pytest.fixture(autouse=True)
def isolated_phase5c_env(tmp_path, monkeypatch):
    db_file = tmp_path / "phase5c.db"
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


def _register_doctor_with_patient(email: str = "doc5c@clinic.test", clinic_name: str = "Phase 5C Clinic"):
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
        json={
            "patient_code": "P-5C-001",
            "full_name": "Phase 5C Patient",
            "date_of_birth": "1975-04-12",
            "sex": "F",
        },
    ).json()["id"]
    return c, doctor, clinic_id, patient_id, headers


def _create_reviewed_report(client: TestClient, patient_id: str, headers: dict, tmp_path) -> tuple[dict, dict, dict]:
    t = np.linspace(0, 10, 1000, endpoint=False)
    sig = np.column_stack([0.6 * np.sin(2 * np.pi * (1.2 + 0.05 * i) * t) for i in range(12)]).astype(
        np.float64
    )
    wfdb.wrsamp(
        "rec_5c",
        fs=100,
        units=["mV"] * 12,
        sig_name=CANONICAL_LEADS,
        p_signal=sig,
        fmt=["16"] * 12,
        write_dir=str(tmp_path),
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.write(tmp_path / "rec_5c.hea", arcname="rec_5c.hea")
        zf.write(tmp_path / "rec_5c.dat", arcname="rec_5c.dat")

    study = client.post(
        f"/patients/{patient_id}/studies/upload",
        headers=headers,
        files={"file": ("rec_5c.zip", buf.getvalue(), "application/zip")},
        data={"record_label": "5C ECG"},
    ).json()
    analysis = client.post(f"/studies/{study['id']}/analyses", headers=headers, json={}).json()
    draft = client.post(
        f"/analyses/{analysis['id']}/reports",
        headers=headers,
        json={
            "report_scope": "full_explainable",
            "clinical_interpretation": "Normal sinus rhythm; no acute ischemic ST changes.",
            "recommendations": "Routine annual follow-up.",
            "doctor_notes": "Clean 12-lead baseline.",
        },
    ).json()
    reviewed = client.patch(
        f"/reports/{draft['id']}",
        headers=headers,
        json={
            "expected_version": draft["version"],
            "target_status": "REVIEWED",
            "review_attestation": True,
        },
    ).json()
    return study, analysis, reviewed


def test_pdf_generator_content_separation_and_missing_explanation():
    pdf_bytes = generate_medical_report_pdf(
        report_data={
            "id": "rep_unit_1",
            "report_scope": "summary",
            "created_at_utc": "2026-12-02T00:00:00Z",
            "finalized_at_utc": "2026-12-02T00:05:00Z",
            "author_doctor_name": "Dr. Alpha",
            "reviewed_by_doctor_name": "Dr. Alpha",
            "finalized_by_doctor_name": "Dr. Alpha",
            "clinical_interpretation": "Physician interpretation <sinus> & stable.",
            "recommendations": "Follow up in 6 months.",
            "doctor_notes": None,
        },
        patient_data={"patient_code": "P-1", "full_name": "Test Patient", "date_of_birth": None, "sex": None},
        study_data={
            "record_label": "Baseline",
            "original_filename": "rec.zip",
            "source_format": "wfdb",
            "sampling_rate_hz": 100,
            "num_samples": 1000,
        },
        ai_summary={
            "analysis_id": "ana_1",
            "model_name": "Baseline 1D CNN",
            "model_version": "baseline_1dcnn_best.pt",
            "temperature": 1.113,
            "predicted_class": "CD",
            "probabilities": {"NORM": 0.115, "MI": 0.331, "STTC": 0.164, "CD": 0.504, "HYP": 0.024},
            "has_explanation": False,
        },
    )
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 1000


def test_finalize_and_download_pdf_without_rerunning_inference(tmp_path, monkeypatch):
    client, doctor, _, patient_id, headers = _register_doctor_with_patient()
    _, _, reviewed = _create_reviewed_report(client, patient_id, headers, tmp_path)

    # Cannot download PDF before finalization
    assert client.get(f"/reports/{reviewed['id']}/pdf").status_code == 409

    # Finalize
    fin = client.post(
        f"/reports/{reviewed['id']}/finalize",
        headers=headers,
        json={"expected_version": reviewed["version"]},
    )
    assert fin.status_code == 200, fin.text
    fin_data = fin.json()
    assert fin_data["status"] == "FINALIZED"
    assert fin_data["has_pdf"] is True
    assert fin_data["finalized_by_doctor_id"] == doctor["id"]
    assert fin_data["finalized_at_utc"] is not None
    assert fin_data["pdf_checksum_sha256"] is not None
    assert "pdf_storage_key" not in json.dumps(fin_data)

    # Finalized report is immutable
    assert (
        client.patch(
            f"/reports/{reviewed['id']}",
            headers=headers,
            json={"expected_version": fin_data["version"], "doctor_notes": "Tamper"},
        ).status_code
        == 409
    )

    # Historical download never reruns AI inference
    def fail_inference(*args, **kwargs):
        raise AssertionError("Inference must not run when downloading a finalized PDF!")

    monkeypatch.setattr(model_service, "predict", fail_inference)
    monkeypatch.setattr(model_service, "explain", fail_inference)

    dl = client.get(f"/reports/{reviewed['id']}/pdf")
    assert dl.status_code == 200
    assert dl.headers["content-type"] == "application/pdf"
    assert "attachment" in dl.headers["content-disposition"]
    assert dl.headers["x-content-type-options"] == "nosniff"
    assert dl.headers["cache-control"] == "no-store"
    assert dl.content.startswith(b"%PDF-")
    assert hashlib.sha256(dl.content).hexdigest() == fin_data["pdf_checksum_sha256"]

    with get_session_factory()() as db:
        events = {
            e.event_type
            for e in db.execute(select(AuditEvent).where(AuditEvent.report_id == reviewed["id"]))
            .scalars()
            .all()
        }
        assert {"REPORT_FINALIZED", "REPORT_PDF_DOWNLOADED"}.issubset(events)


def test_finalize_rejections_and_failure_cleanup(tmp_path, monkeypatch):
    client, _, _, patient_id, headers = _register_doctor_with_patient()
    _, analysis, reviewed = _create_reviewed_report(client, patient_id, headers, tmp_path)

    # DRAFT cannot be finalized directly (force_new analysis for a separate DRAFT report)
    ana2 = client.post(f"/studies/{reviewed['study_id']}/analyses", headers=headers, json={"force_new": True}).json()
    draft2 = client.post(f"/analyses/{ana2['id']}/reports", headers=headers, json={}).json()
    assert draft2["status"] == "DRAFT"
    assert (
        client.post(
            f"/reports/{draft2['id']}/finalize",
            headers=headers,
            json={"expected_version": draft2["version"]},
        ).status_code
        == 409
    )

    # Empty clinical_interpretation rejected if cleared before finalize
    with get_session_factory()() as db:
        row = db.execute(select(MedicalReport).where(MedicalReport.id == reviewed["id"])).scalar_one()
        row.clinical_interpretation = "   "
        db.commit()
    refreshed = client.get(f"/reports/{reviewed['id']}").json()
    assert (
        client.post(
            f"/reports/{reviewed['id']}/finalize",
            headers=headers,
            json={"expected_version": refreshed["version"]},
        ).status_code
        == 400
    )

    # Restore valid interpretation
    with get_session_factory()() as db:
        row = db.execute(select(MedicalReport).where(MedicalReport.id == reviewed["id"])).scalar_one()
        row.clinical_interpretation = "Valid interpretation."
        db.commit()
    refreshed = client.get(f"/reports/{reviewed['id']}").json()

    # Storage failure leaves report REVIEWED
    with monkeypatch.context() as m:
        m.setattr(
            LocalPrivateStorage,
            "put_bytes",
            lambda *a, **kw: (_ for _ in ()).throw(OSError("Disk full")),
        )
        fail_store = client.post(
            f"/reports/{reviewed['id']}/finalize",
            headers=headers,
            json={"expected_version": refreshed["version"]},
        )
        assert fail_store.status_code == 500
    assert client.get(f"/reports/{reviewed['id']}").json()["status"] == "REVIEWED"

    # DB commit failure triggers storage cleanup and leaves report REVIEWED
    deleted_keys = []
    orig_delete = LocalPrivateStorage.delete

    def spy_delete(self, key: str):
        deleted_keys.append(key)
        return orig_delete(self, key)

    from sqlalchemy.orm import Session as SASession

    with monkeypatch.context() as m:
        m.setattr(LocalPrivateStorage, "delete", spy_delete)
        m.setattr(
            SASession,
            "commit",
            lambda self: (_ for _ in ()).throw(RuntimeError("Simulated DB failure")),
        )
        fail_db = client.post(
            f"/reports/{reviewed['id']}/finalize",
            headers=headers,
            json={"expected_version": refreshed["version"]},
        )
        assert fail_db.status_code == 500

    assert len(deleted_keys) == 1
    assert client.get(f"/reports/{reviewed['id']}").json()["status"] == "REVIEWED"


def test_concurrent_finalization_and_corrupted_pdf_rejection(tmp_path):
    client, _, _, patient_id, headers = _register_doctor_with_patient()
    _, _, reviewed = _create_reviewed_report(client, patient_id, headers, tmp_path)

    def _attempt():
        return client.post(
            f"/reports/{reviewed['id']}/finalize",
            headers=headers,
            json={"expected_version": reviewed["version"]},
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [f.result() for f in [pool.submit(_attempt) for _ in range(2)]]

    statuses = sorted(r.status_code for r in results)
    assert statuses == [200, 409]

    # Corrupt stored PDF bytes -> download rejects with 500 checksum mismatch
    with get_session_factory()() as db:
        row = db.execute(select(MedicalReport).where(MedicalReport.id == reviewed["id"])).scalar_one()
        storage = LocalPrivateStorage()
        storage.put_bytes(row.pdf_storage_key, b"%PDF-1.4 CORRUPTED", content_type="application/pdf")

    corrupt_dl = client.get(f"/reports/{reviewed['id']}/pdf")
    assert corrupt_dl.status_code == 500
    assert "integrity" in corrupt_dl.json()["detail"].lower()


def test_pdf_authorization_cross_clinic_and_membership_revocation(tmp_path):
    doc1, _, clinic1, patient1, h1 = _register_doctor_with_patient("owner5c@clinic.test", "Clinic 5C-1")
    doc2, doc2_info, _, _, h2 = _register_doctor_with_patient("peer5c@clinic.test", "Clinic 5C-2")
    _, _, reviewed = _create_reviewed_report(doc1, patient1, h1, tmp_path)

    # Cross-clinic doctor cannot finalize
    assert (
        doc2.post(
            f"/reports/{reviewed['id']}/finalize",
            headers=h2,
            json={"expected_version": reviewed["version"]},
        ).status_code
        == 403
    )

    fin = doc1.post(
        f"/reports/{reviewed['id']}/finalize",
        headers=h1,
        json={"expected_version": reviewed["version"]},
    )
    assert fin.status_code == 200

    # Unauthenticated and cross-clinic PDF download denied
    anon = TestClient(app)
    assert anon.get(f"/reports/{reviewed['id']}/pdf").status_code == 401
    assert doc2.get(f"/reports/{reviewed['id']}/pdf").status_code == 403

    # Add doc2 -> PDF download succeeds; revoke -> immediately denied
    assert (
        doc1.post(
            f"/clinics/{clinic1}/members",
            headers=h1,
            json={"email": doc2_info["email"], "role": "DOCTOR"},
        ).status_code
        == 201
    )
    assert doc2.get(f"/reports/{reviewed['id']}/pdf").status_code == 200

    assert doc1.delete(f"/clinics/{clinic1}/members/{doc2_info['id']}", headers=h1).status_code == 200
    assert doc2.get(f"/reports/{reviewed['id']}/pdf").status_code == 403


def test_multi_worker_finalization_race_preserves_winning_pdf_and_isolates_cleanup(tmp_path, monkeypatch):
    """Simulate two independent worker processes bypassing the in-process threading lock."""
    import contextlib
    from fastapi import HTTPException
    from backend.schemas import MedicalReportFinalizeRequest
    from backend.services import report_service

    client, doctor, _, patient_id, headers = _register_doctor_with_patient()
    _, _, reviewed = _create_reviewed_report(client, patient_id, headers, tmp_path)

    # Bypass in-process lock to simulate two separate worker processes
    monkeypatch.setattr(report_service, "_get_report_lock", lambda _rid: contextlib.nullcontext())

    stored_keys = []
    deleted_keys = []
    orig_put = LocalPrivateStorage.put_bytes
    orig_delete = LocalPrivateStorage.delete

    def spy_put(self, key: str, data: bytes, content_type: str = "application/octet-stream"):
        stored_keys.append(key)
        return orig_put(self, key, data, content_type=content_type)

    def spy_delete(self, key: str):
        deleted_keys.append(key)
        return orig_delete(self, key)

    monkeypatch.setattr(LocalPrivateStorage, "put_bytes", spy_put)
    monkeypatch.setattr(LocalPrivateStorage, "delete", spy_delete)

    # Force Worker B to generate its PDF before Worker A commits, then Worker A commits first
    import threading

    barrier = threading.Barrier(2, timeout=5)
    orig_generate = report_service.generate_medical_report_pdf

    def synced_generate(*args, **kwargs):
        res = orig_generate(*args, **kwargs)
        barrier.wait()
        return res

    monkeypatch.setattr(report_service, "generate_medical_report_pdf", synced_generate)

    factory = get_session_factory()
    outcomes = []

    def worker_call():
        with factory() as db:
            try:
                res = report_service.finalize_report(
                    db,
                    reviewed["id"],
                    doctor["id"],
                    MedicalReportFinalizeRequest(expected_version=reviewed["version"]),
                )
                outcomes.append(("ok", res))
            except HTTPException as exc:
                outcomes.append(("err", exc.status_code))

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(worker_call)
        f2 = pool.submit(worker_call)
        f1.result()
        f2.result()

    ok_outcomes = [o for o in outcomes if o[0] == "ok"]
    err_outcomes = [o for o in outcomes if o[0] == "err"]
    assert len(ok_outcomes) == 1
    assert err_outcomes == [("err", 409)]

    # Two distinct storage keys were written; only the losing key was deleted
    assert len(stored_keys) == 2
    assert len(set(stored_keys)) == 2
    assert len(deleted_keys) == 1

    with factory() as db:
        row = db.execute(select(MedicalReport).where(MedicalReport.id == reviewed["id"])).scalar_one()
        winning_key = row.pdf_storage_key
        assert winning_key in stored_keys
        assert winning_key not in deleted_keys
        storage = LocalPrivateStorage()
        assert storage.exists(winning_key)
        raw_pdf = storage.get_bytes(winning_key)
        assert raw_pdf.startswith(b"%PDF-")
        assert hashlib.sha256(raw_pdf).hexdigest() == row.pdf_checksum_sha256

    # Retry after successful finalization returns 409 without overwriting winning PDF
    retry = client.post(
        f"/reports/{reviewed['id']}/finalize",
        headers=headers,
        json={"expected_version": reviewed["version"] + 1},
    )
    assert retry.status_code == 409
    assert LocalPrivateStorage().get_bytes(winning_key) == raw_pdf


def test_failed_cleanup_never_leaves_report_pointing_to_uncommitted_pdf(tmp_path, monkeypatch):
    client, _, _, patient_id, headers = _register_doctor_with_patient()
    _, _, reviewed = _create_reviewed_report(client, patient_id, headers, tmp_path)

    from sqlalchemy.orm import Session as SASession

    with monkeypatch.context() as m:
        m.setattr(
            LocalPrivateStorage,
            "delete",
            lambda self, key: (_ for _ in ()).throw(OSError("Cleanup failed")),
        )
        m.setattr(
            SASession,
            "commit",
            lambda self: (_ for _ in ()).throw(RuntimeError("DB commit failed")),
        )
        resp = client.post(
            f"/reports/{reviewed['id']}/finalize",
            headers=headers,
            json={"expected_version": reviewed["version"]},
        )
        assert resp.status_code == 500

    with get_session_factory()() as db:
        row = db.execute(select(MedicalReport).where(MedicalReport.id == reviewed["id"])).scalar_one()
        assert row.status == "REVIEWED"
        assert row.pdf_storage_key is None
        assert row.pdf_checksum_sha256 is None
