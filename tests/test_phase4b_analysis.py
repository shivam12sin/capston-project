"""
Phase 4B Tests: Persistent AI Analysis, Grad-CAM Persistence, Lifecycle & Failure
Handling, Idempotency/Concurrency, Authorization & Revocation, and Alembic 0004.
"""

from concurrent.futures import ThreadPoolExecutor
import io
import json
import math
import zipfile

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import numpy as np
import pytest
from sqlalchemy import inspect, select
import wfdb

from backend.app import app
from backend.database import build_engine, get_session_factory, init_db
from backend.models.audit import AuditEvent
from backend.models.ecg_study import ECGStudy
from backend.models.explanation import Explanation
from backend.models.prediction import Prediction
from backend.security.rate_limit import auth_rate_limiter
from backend.services import analysis_service
from backend.services.ecg_ingestion import CANONICAL_LEADS
from backend.services.model_service import model_service
from ml.security.encryption import generate_key_b64


@pytest.fixture(autouse=True)
def isolated_phase4b_env(tmp_path, monkeypatch):
    db_file = tmp_path / "phase4b.db"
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


def _register_doctor_with_patient(email: str = "doc4b@clinic.test", clinic_name: str = "Cardiology Clinic"):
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
        json={"patient_code": "P-4B-001", "full_name": "Phase 4B Patient"},
    ).json()["id"]
    return c, doctor, clinic_id, patient_id, headers


def _build_wfdb_zip_bytes(tmp_path, record_name: str = "rec_4b") -> bytes:
    t = np.linspace(0, 10, 1000, endpoint=False)
    sig = np.column_stack([0.6 * np.sin(2 * np.pi * (1.2 + 0.05 * i) * t) for i in range(12)]).astype(
        np.float64
    )
    wfdb.wrsamp(
        record_name,
        fs=100,
        units=["mV"] * 12,
        sig_name=CANONICAL_LEADS,
        p_signal=sig,
        fmt=["16"] * 12,
        write_dir=str(tmp_path),
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.write(tmp_path / f"{record_name}.hea", arcname=f"{record_name}.hea")
        zf.write(tmp_path / f"{record_name}.dat", arcname=f"{record_name}.dat")
    return buf.getvalue()


def _upload_wfdb_study(client: TestClient, patient_id: str, headers: dict, tmp_path) -> dict:
    zip_bytes = _build_wfdb_zip_bytes(tmp_path)
    resp = client.post(
        f"/patients/{patient_id}/studies/upload",
        headers=headers,
        files={"file": ("ptbxl_sample.zip", zip_bytes, "application/zip")},
        data={"record_label": "PTB-XL 12-Lead"},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _upload_pdf_study(client: TestClient, patient_id: str, headers: dict) -> dict:
    pdf_bytes = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"
    resp = client.post(
        f"/patients/{patient_id}/studies/upload",
        headers=headers,
        files={"file": ("ecg_report.pdf", pdf_bytes, "application/pdf")},
        data={"record_label": "External PDF"},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


# --- A. Inference Tests ---


def test_wfdb_study_analysis_uses_existing_model_and_gradcam(tmp_path, monkeypatch):
    client, doctor, clinic_id, patient_id, headers = _register_doctor_with_patient()
    study = _upload_wfdb_study(client, patient_id, headers, tmp_path)

    predict_calls = []
    explain_calls = []
    orig_predict = model_service.predict
    orig_explain = model_service.explain

    def spy_predict(*args, **kwargs):
        predict_calls.append(kwargs.get("record_id"))
        return orig_predict(*args, **kwargs)

    def spy_explain(*args, **kwargs):
        explain_calls.append(kwargs.get("target_class"))
        return orig_explain(*args, **kwargs)

    monkeypatch.setattr(model_service, "predict", spy_predict)
    monkeypatch.setattr(model_service, "explain", spy_explain)

    resp = client.post(f"/studies/{study['id']}/analyses", headers=headers, json={})
    assert resp.status_code == 201, resp.text
    data = resp.json()

    assert len(predict_calls) == 1
    assert len(explain_calls) == 1
    assert data["status"] == "COMPLETED"
    assert data["study_id"] == study["id"]
    assert data["patient_id"] == patient_id
    assert data["clinic_id"] == clinic_id
    assert data["requested_by_doctor_id"] == doctor["id"]
    assert data["has_explanation"] is True
    assert data["predicted_class"] in {"NORM", "MI", "STTC", "CD", "HYP"}

    probs = data["probabilities"]
    assert set(probs.keys()) == {"NORM", "MI", "STTC", "CD", "HYP"}
    for v in probs.values():
        assert isinstance(v, float) and math.isfinite(v) and 0.0 <= v <= 1.0
    expected_top = max(probs.keys(), key=lambda k: probs[k])
    assert data["predicted_class"] == expected_top
    assert explain_calls[0] == expected_top


def test_pdf_study_rejected_for_analysis():
    client, _, _, patient_id, headers = _register_doctor_with_patient()
    pdf_study = _upload_pdf_study(client, patient_id, headers)
    assert pdf_study["ai_analyzable"] is False

    resp = client.post(f"/studies/{pdf_study['id']}/analyses", headers=headers, json={})
    assert resp.status_code == 400
    assert "not AI-analyzable" in resp.json()["detail"]


def test_missing_or_invalid_normalized_waveform_fails_cleanly(tmp_path):
    client, _, _, patient_id, headers = _register_doctor_with_patient()
    study = _upload_wfdb_study(client, patient_id, headers, tmp_path)

    # Corrupt normalized waveform file by deleting it from private storage
    with get_session_factory()() as db:
        s_row = db.execute(select(ECGStudy).where(ECGStudy.id == study["id"])).scalar_one()
        storage = analysis_service.get_storage_backend()
        storage.delete(s_row.normalized_storage_key)

    resp = client.post(f"/studies/{study['id']}/analyses", headers=headers, json={})
    assert resp.status_code == 500

    with get_session_factory()() as db:
        preds = db.execute(select(Prediction).where(Prediction.study_id == study["id"])).scalars().all()
        assert len(preds) == 1
        assert preds[0].status == "FAILED"
        assert preds[0].predicted_class is None
        exps = db.execute(select(Explanation).where(Explanation.prediction_id == preds[0].id)).scalars().all()
        assert exps == []


# --- B. Persistence, Idempotency & Failure Handling Tests ---


def test_analysis_and_gradcam_survive_reload_without_rerunning_inference(tmp_path, monkeypatch):
    client, _, _, patient_id, headers = _register_doctor_with_patient()
    study = _upload_wfdb_study(client, patient_id, headers, tmp_path)

    create_resp = client.post(f"/studies/{study['id']}/analyses", headers=headers, json={})
    assert create_resp.status_code == 201
    created = create_resp.json()

    # Ensure reopening saved analysis does NOT invoke model_service.predict or explain
    def fail_if_called(*args, **kwargs):
        raise AssertionError("Inference must not be rerun when retrieving persisted results!")

    monkeypatch.setattr(model_service, "predict", fail_if_called)
    monkeypatch.setattr(model_service, "explain", fail_if_called)

    detail_resp = client.get(f"/analyses/{created['id']}")
    assert detail_resp.status_code == 200
    assert detail_resp.json()["probabilities"] == created["probabilities"]
    assert detail_resp.json()["predicted_class"] == created["predicted_class"]

    exp_resp = client.get(f"/analyses/{created['id']}/explanation")
    assert exp_resp.status_code == 200
    exp_data = exp_resp.json()
    assert exp_data["analysis_id"] == created["id"]
    assert exp_data["target_class"] == created["predicted_class"]
    assert len(exp_data["heatmap"]) == 1000
    assert all(math.isfinite(x) for x in exp_data["heatmap"])
    assert exp_data["lead_names"] == CANONICAL_LEADS
    assert "heatmap_storage_key" not in json.dumps(exp_data)

    study_hist = client.get(f"/studies/{study['id']}/analyses")
    assert study_hist.status_code == 200
    assert len(study_hist.json()) == 1

    patient_hist = client.get(f"/patients/{patient_id}/analyses")
    assert patient_hist.status_code == 200
    assert len(patient_hist.json()) == 1

    wf_resp = client.get(f"/studies/{study['id']}/waveform")
    assert wf_resp.status_code == 200
    assert len(wf_resp.json()["waveform"]) == 12
    assert len(wf_resp.json()["waveform"][0]) == 1000


def test_duplicate_clicks_and_concurrent_requests_do_not_duplicate_analyses(tmp_path):
    client, _, _, patient_id, headers = _register_doctor_with_patient()
    study = _upload_wfdb_study(client, patient_id, headers, tmp_path)

    def _run_once():
        return client.post(
            f"/studies/{study['id']}/analyses",
            headers=headers,
            json={"idempotency_key": "double-click-key"},
        )

    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(_run_once) for _ in range(3)]
        responses = [f.result() for f in futures]

    assert all(r.status_code == 201 for r in responses)
    ids = {r.json()["id"] for r in responses}
    assert len(ids) == 1

    # Second call without idempotency key also reuses completed analysis when force_new=False
    second = client.post(f"/studies/{study['id']}/analyses", headers=headers, json={})
    assert second.status_code == 201
    assert second.json()["id"] in ids
    assert second.json()["reused_existing"] is True


def test_model_failure_marks_failed_and_leaves_no_completed_or_explanation(tmp_path, monkeypatch):
    client, _, _, patient_id, headers = _register_doctor_with_patient()
    study = _upload_wfdb_study(client, patient_id, headers, tmp_path)

    def boom(*args, **kwargs):
        raise RuntimeError("Simulated inference crash")

    monkeypatch.setattr(model_service, "predict", boom)

    resp = client.post(f"/studies/{study['id']}/analyses", headers=headers, json={})
    assert resp.status_code == 500

    with get_session_factory()() as db:
        preds = db.execute(select(Prediction).where(Prediction.study_id == study["id"])).scalars().all()
        assert len(preds) == 1
        assert preds[0].status == "FAILED"
        assert "Simulated inference crash" in (preds[0].error_message or "")
        exps = db.execute(select(Explanation)).scalars().all()
        assert exps == []
        failed_audits = db.execute(
            select(AuditEvent).where(AuditEvent.event_type == "ANALYSIS_FAILED")
        ).scalars().all()
        assert len(failed_audits) == 1


# --- C. Authorization & Audit Tests ---


def test_cross_clinic_access_and_membership_revocation_block_analyses(tmp_path):
    doc1, _, clinic1, patient1, h1 = _register_doctor_with_patient("owner4b@clinic.test", "Clinic One")
    doc2, doc2_info, _, _, h2 = _register_doctor_with_patient("peer4b@clinic.test", "Clinic Two")
    study = _upload_wfdb_study(doc1, patient1, h1, tmp_path)

    # Unauthenticated rejected
    anon = TestClient(app)
    assert anon.post(f"/studies/{study['id']}/analyses", json={}).status_code == 401

    # Cross-clinic doctor cannot trigger analysis
    assert doc2.post(f"/studies/{study['id']}/analyses", headers=h2, json={}).status_code == 403

    # Owner runs analysis
    ana_resp = doc1.post(f"/studies/{study['id']}/analyses", headers=h1, json={})
    assert ana_resp.status_code == 201
    analysis_id = ana_resp.json()["id"]

    # Cross-clinic doctor cannot view analysis, explanation, study history, or patient history
    assert doc2.get(f"/analyses/{analysis_id}").status_code == 403
    assert doc2.get(f"/analyses/{analysis_id}/explanation").status_code == 403
    assert doc2.get(f"/studies/{study['id']}/analyses").status_code == 403
    assert doc2.get(f"/patients/{patient1}/analyses").status_code == 403

    # Add doc2 to clinic1 -> doc2 can view saved analysis & explanation
    add_mem = doc1.post(
        f"/clinics/{clinic1}/members",
        headers=h1,
        json={"email": doc2_info["email"], "role": "DOCTOR"},
    )
    assert add_mem.status_code == 201
    assert doc2.get(f"/analyses/{analysis_id}").status_code == 200
    assert doc2.get(f"/analyses/{analysis_id}/explanation").status_code == 200

    # Revoke doc2 membership -> access immediately denied
    rev = doc1.delete(f"/clinics/{clinic1}/members/{doc2_info['id']}", headers=h1)
    assert rev.status_code == 200
    assert doc2.get(f"/analyses/{analysis_id}").status_code == 403
    assert doc2.get(f"/analyses/{analysis_id}/explanation").status_code == 403
    assert doc2.get(f"/studies/{study['id']}/analyses").status_code == 403
    assert doc2.get(f"/patients/{patient1}/analyses").status_code == 403


def test_alembic_0004_upgrade_and_downgrade(tmp_path):
    mig_db = tmp_path / "alembic_4b.db"
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{mig_db}")

    command.upgrade(cfg, "head")
    eng = build_engine(f"sqlite:///{mig_db}")
    insp = inspect(eng)
    pred_cols = {c["name"] for c in insp.get_columns("predictions")}
    exp_cols = {c["name"] for c in insp.get_columns("explanations")}
    assert {"patient_id", "clinic_id", "requested_by_doctor_id", "status", "predicted_class", "prob_norm"}.issubset(
        pred_cols
    )
    assert {"model_name", "model_version", "lead_names_json", "num_samples", "sampling_rate_hz"}.issubset(exp_cols)

    command.downgrade(cfg, "0003_ecg_study_ingestion_fields")
    insp_after = inspect(build_engine(f"sqlite:///{mig_db}"))
    assert "predicted_class" not in {c["name"] for c in insp_after.get_columns("predictions")}
    command.upgrade(cfg, "head")


def test_db_partial_unique_index_blocks_multi_worker_active_race_and_allows_retry(tmp_path):
    from sqlalchemy.exc import IntegrityError

    client, doctor, clinic_id, patient_id, headers = _register_doctor_with_patient()
    study = _upload_wfdb_study(client, patient_id, headers, tmp_path)

    factory = get_session_factory()
    with factory() as s1, factory() as s2:
        s1.add(
            Prediction(
                id="ana_worker_1",
                study_id=study["id"],
                patient_id=patient_id,
                clinic_id=clinic_id,
                requested_by_doctor_id=doctor["id"],
                status="PROCESSING",
            )
        )
        s1.commit()

        # Independent second session (simulating another worker process) cannot reserve a second PROCESSING row
        s2.add(
            Prediction(
                id="ana_worker_2",
                study_id=study["id"],
                patient_id=patient_id,
                clinic_id=clinic_id,
                requested_by_doctor_id=doctor["id"],
                status="PROCESSING",
            )
        )
        with pytest.raises(IntegrityError):
            s2.commit()
        s2.rollback()

        # Also verify run_study_analysis returns the active PROCESSING row instead of failing
        resp = client.post(f"/studies/{study['id']}/analyses", headers=headers, json={"force_new": True})
        assert resp.status_code == 201
        assert resp.json()["id"] == "ana_worker_1"
        assert resp.json()["reused_existing"] is True

        # Transition active row to FAILED -> retry now succeeds cleanly
        row1 = s1.execute(select(Prediction).where(Prediction.id == "ana_worker_1")).scalar_one()
        row1.status = "FAILED"
        row1.error_message = "Transient failure"
        s1.commit()

    retry_resp = client.post(f"/studies/{study['id']}/analyses", headers=headers, json={})
    assert retry_resp.status_code == 201
    assert retry_resp.json()["status"] == "COMPLETED"
    assert retry_resp.json()["id"] != "ana_worker_1"


def test_cleanup_failure_logs_warning_without_masking_persistence_error(tmp_path, monkeypatch, caplog):
    from backend.storage.private_storage import LocalPrivateStorage

    client, _, _, patient_id, headers = _register_doctor_with_patient()
    study = _upload_wfdb_study(client, patient_id, headers, tmp_path)

    def fail_delete(self, key: str):
        raise OSError("Simulated storage delete failure")

    def fail_add(self, instance, *args, **kwargs):
        if isinstance(instance, Explanation):
            raise RuntimeError("Simulated DB Explanation insert failure")
        return orig_add(self, instance, *args, **kwargs)

    from sqlalchemy.orm import Session as SASession

    orig_add = SASession.add
    monkeypatch.setattr(LocalPrivateStorage, "delete", fail_delete)
    monkeypatch.setattr(SASession, "add", fail_add)

    logged_warnings = []
    monkeypatch.setattr(
        analysis_service.logger,
        "warning",
        lambda msg, *args: logged_warnings.append(msg % args if args else msg),
    )

    resp = client.post(f"/studies/{study['id']}/analyses", headers=headers, json={})

    assert resp.status_code == 500
    assert any("Failed to clean up orphaned Grad-CAM artifact" in w for w in logged_warnings)

    with get_session_factory()() as db:
        preds = db.execute(select(Prediction).where(Prediction.study_id == study["id"])).scalars().all()
        assert len(preds) == 1
        assert preds[0].status == "FAILED"


def test_alembic_0004_preserves_legacy_prediction_and_explanation_rows(tmp_path):
    from sqlalchemy import text

    mig_db = tmp_path / "legacy_4b.db"
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{mig_db}")
    command.upgrade(cfg, "0003_ecg_study_ingestion_fields")

    eng = build_engine(f"sqlite:///{mig_db}")
    with eng.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO doctors (id, email, full_name, specialty, password_hash, created_at_utc) "
                "VALUES ('doc_leg', 'leg@clinic.test', 'Dr Legacy', 'Cardiology', 'hash', '2026-01-01T00:00:00Z')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO clinics (id, name, join_code_hash, created_by_doctor_id, created_at_utc) "
                "VALUES ('cli_leg', 'Legacy Clinic', 'joinhash', 'doc_leg', '2026-01-01T00:00:00Z')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO patients (id, clinic_id, created_by_doctor_id, patient_code, full_name, created_at_utc) "
                "VALUES ('pat_leg', 'cli_leg', 'doc_leg', 'LEG-1', 'Legacy Patient', '2026-01-01T00:00:00Z')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO ecg_studies (id, patient_id, clinic_id, uploaded_by_doctor_id, record_label, "
                "sampling_rate_hz, num_samples, storage_key, checksum_sha256, created_at_utc) "
                "VALUES ('stu_leg', 'pat_leg', 'cli_leg', 'doc_leg', 'Legacy ECG', 100, 1000, 'k1', 'chk1', '2026-01-01T00:00:00Z')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO predictions (id, study_id, model_name, temperature, decision_threshold, "
                "raw_probs_json, calibrated_probs_json, binary_preds_json, latency_ms, created_at_utc) "
                "VALUES ('pred_leg', 'stu_leg', 'Baseline 1D CNN', 1.113, 0.5, '{}', '{}', '{}', 12.0, '2026-01-01T00:00:00Z')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO explanations (id, prediction_id, target_class, heatmap_storage_key, "
                "peak_activation_time_s, top_leads_json, created_at_utc) "
                "VALUES ('exp_leg', 'pred_leg', 'NORM', 'hkey', 1.2, '[]', '2026-01-01T00:00:00Z')"
            )
        )

    command.upgrade(cfg, "head")
    with build_engine(f"sqlite:///{mig_db}").connect() as conn:
        assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1
        assert conn.execute(text("PRAGMA foreign_key_check")).fetchall() == []
        pred_row = conn.execute(text("SELECT id, status, model_version FROM predictions WHERE id='pred_leg'")).fetchone()
        exp_row = conn.execute(text("SELECT id, prediction_id, model_version, num_samples FROM explanations WHERE id='exp_leg'")).fetchone()
        assert pred_row is not None and pred_row[1] == "COMPLETED"
        assert exp_row is not None and exp_row[1] == "pred_leg" and exp_row[3] == 1000

    insp_up = inspect(build_engine(f"sqlite:///{mig_db}"))
    assert "uq_predictions_active_study" in {i["name"] for i in insp_up.get_indexes("predictions")}

    command.downgrade(cfg, "0003_ecg_study_ingestion_fields")
    with build_engine(f"sqlite:///{mig_db}").connect() as conn:
        assert conn.execute(text("PRAGMA foreign_key_check")).fetchall() == []
        assert conn.execute(text("SELECT id, prediction_id FROM explanations WHERE id='exp_leg'")).fetchone() is not None

    command.upgrade(cfg, "head")
    with build_engine(f"sqlite:///{mig_db}").connect() as conn:
        assert conn.execute(text("PRAGMA foreign_key_check")).fetchall() == []
        assert conn.execute(text("SELECT id, prediction_id FROM explanations WHERE id='exp_leg'")).fetchone() is not None
