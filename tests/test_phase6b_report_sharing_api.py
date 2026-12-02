"""
Phase 6B Tests: Secure Doctor-to-Doctor Report Sharing APIs, Per-Share DEK
Envelope Encryption, Separate Nonces, Canonical AAD, Immutable JSON/PDF
Snapshots, Sender-Wide Idempotency, Concurrency, Expiration, Revocation,
Doctor Deactivation, Audit Retention, and Migration 0008.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import zipfile

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import numpy as np
import pytest
from sqlalchemy import inspect, select, text
import wfdb

from backend.app import app
from backend.database import build_engine, get_session_factory, init_db
from backend.models.audit import AuditEvent
from backend.models.doctor import Doctor
from backend.models.report import MedicalReport
from backend.models.sharing import ReportShare
from backend.security.rate_limit import auth_rate_limiter
from backend.services import share_service
from backend.services.ecg_ingestion import CANONICAL_LEADS
from backend.storage.private_storage import LocalPrivateStorage
from ml.security.encryption import generate_key_b64


@pytest.fixture(autouse=True)
def isolated_phase6b_env(tmp_path, monkeypatch):
    db_file = tmp_path / "phase6b.db"
    storage_dir = tmp_path / "private_storage"
    monkeypatch.setenv("SQLITE_DB_PATH", str(db_file))
    monkeypatch.setenv("PRIVATE_STORAGE_DIR", str(storage_dir))
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("AES_KEY_B64", generate_key_b64())
    monkeypatch.setenv("ACTIVE_KEK_VERSION", "v1")
    monkeypatch.delenv("AES_KEYRING_JSON", raising=False)
    monkeypatch.delenv("AES_KEK_V2_B64", raising=False)
    monkeypatch.setenv("AUTH_RATE_LIMIT_MAX", "300")
    auth_rate_limiter.reset()
    init_db(str(db_file))
    yield db_file, storage_dir
    auth_rate_limiter.reset()


def _register_doctor_with_patient(email: str, clinic_name: str):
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
        json={"patient_code": f"P-{doctor['id'][:6]}", "full_name": "Deidentified Patient"},
    ).json()["id"]
    return c, doctor, clinic_id, patient_id, headers


def _create_finalized_report(client: TestClient, patient_id: str, headers: dict, tmp_path, rec_name: str = "rec_6b") -> dict:
    t = np.linspace(0, 10, 1000, endpoint=False)
    sig = np.column_stack([0.6 * np.sin(2 * np.pi * (1.2 + 0.05 * i) * t) for i in range(12)]).astype(
        np.float64
    )
    wfdb.wrsamp(
        rec_name,
        fs=100,
        units=["mV"] * 12,
        sig_name=CANONICAL_LEADS,
        p_signal=sig,
        fmt=["16"] * 12,
        write_dir=str(tmp_path),
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.write(tmp_path / f"{rec_name}.hea", arcname=f"{rec_name}.hea")
        zf.write(tmp_path / f"{rec_name}.dat", arcname=f"{rec_name}.dat")

    study = client.post(
        f"/patients/{patient_id}/studies/upload",
        headers=headers,
        files={"file": (f"{rec_name}.zip", buf.getvalue(), "application/zip")},
        data={"record_label": "6B ECG"},
    ).json()
    analysis = client.post(f"/studies/{study['id']}/analyses", headers=headers, json={}).json()
    draft = client.post(
        f"/analyses/{analysis['id']}/reports",
        headers=headers,
        json={"clinical_interpretation": "Conduction pattern noted; correlate clinically."},
    ).json()
    reviewed = client.patch(
        f"/reports/{draft['id']}",
        headers=headers,
        json={"expected_version": draft["version"], "target_status": "REVIEWED", "review_attestation": True},
    ).json()
    finalized = client.post(
        f"/reports/{reviewed['id']}/finalize",
        headers=headers,
        json={"expected_version": reviewed["version"]},
    ).json()
    assert finalized["status"] == "FINALIZED"
    return finalized


def test_only_finalized_reports_can_be_shared(tmp_path):
    doc1, _, _, pat1, h1 = _register_doctor_with_patient("s6b@c1.test", "Clinic 1")
    _, doc2_info, _, _, _ = _register_doctor_with_patient("r6b@c2.test", "Clinic 2")

    t = np.linspace(0, 10, 1000, endpoint=False)
    sig = np.column_stack([0.6 * np.sin(2 * np.pi * (1.2 + 0.05 * i) * t) for i in range(12)]).astype(np.float64)
    wfdb.wrsamp("rec_draft", fs=100, units=["mV"] * 12, sig_name=CANONICAL_LEADS, p_signal=sig, fmt=["16"] * 12, write_dir=str(tmp_path))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.write(tmp_path / "rec_draft.hea", arcname="rec_draft.hea")
        zf.write(tmp_path / "rec_draft.dat", arcname="rec_draft.dat")
    study = doc1.post(f"/patients/{pat1}/studies/upload", headers=h1, files={"file": ("d.zip", buf.getvalue(), "application/zip")}).json()
    ana = doc1.post(f"/studies/{study['id']}/analyses", headers=h1, json={}).json()
    draft = doc1.post(f"/analyses/{ana['id']}/reports", headers=h1, json={"clinical_interpretation": "Draft"}).json()

    # DRAFT rejected
    assert (
        doc1.post(
            f"/reports/{draft['id']}/shares",
            headers=h1,
            json={"recipient_email": doc2_info["email"], "idempotency_key": "idem-draft-1"},
        ).status_code
        == 409
    )

    # REVIEWED rejected
    rev = doc1.patch(
        f"/reports/{draft['id']}",
        headers=h1,
        json={"expected_version": draft["version"], "target_status": "REVIEWED", "review_attestation": True},
    ).json()
    assert (
        doc1.post(
            f"/reports/{rev['id']}/shares",
            headers=h1,
            json={"recipient_email": doc2_info["email"], "idempotency_key": "idem-rev-1"},
        ).status_code
        == 409
    )


def test_cross_clinic_share_open_pdf_acknowledge_and_immutable_snapshot(tmp_path):
    doc1, _, _, pat1, h1 = _register_doctor_with_patient("sender6b@c1.test", "Clinic A")
    doc2, doc2_info, _, _, h2 = _register_doctor_with_patient("Recip6B@c2.test", "Clinic B")
    doc3, _, _, _, h3 = _register_doctor_with_patient("other6b@c3.test", "Clinic C")
    report = _create_finalized_report(doc1, pat1, h1, tmp_path)

    # Recipient email normalized case-insensitively
    share_resp = doc1.post(
        f"/reports/{report['id']}/shares",
        headers=h1,
        json={
            "recipient_email": "  recip6b@c2.test ",
            "share_note": "Please review conduction finding.",
            "include_pdf": True,
            "expires_in_hours": 24,
            "idempotency_key": "share-key-0001",
        },
    )
    assert share_resp.status_code == 201, share_resp.text
    share = share_resp.json()
    assert share["status"] == "sent"
    assert share["recipient_doctor_id"] == doc2_info["id"]
    serialized = json.dumps(share)
    assert "wrapped_dek_b64" not in serialized
    assert "pdf_snapshot_storage_key" not in serialized
    assert "pdf_nonce_b64" not in serialized

    # Verify separate fresh nonces in DB
    with get_session_factory()() as db:
        row = db.execute(select(ReportShare).where(ReportShare.report_id == share["share_id"])).scalar_one()
        assert row.nonce_b64 != row.pdf_nonce_b64

    # Delete original MedicalReport PDF to prove share uses its own immutable snapshots
    with get_session_factory()() as db:
        med_row = db.execute(select(MedicalReport).where(MedicalReport.id == report["id"])).scalar_one()
        LocalPrivateStorage().delete(med_row.pdf_storage_key)

    # Doc3 (unauthorized) gets 403 on everything
    assert doc3.get(f"/reports/{report['id']}/shares").status_code == 403
    assert doc3.post(f"/shares/{share['share_id']}/open", headers=h3).status_code == 403
    assert doc3.get(f"/shares/{share['share_id']}/pdf").status_code == 403
    assert doc3.post(f"/shares/{share['share_id']}/acknowledge", headers=h3).status_code == 403
    assert doc3.post(f"/shares/{share['share_id']}/revoke", headers=h3, json={"expected_version": 1}).status_code == 403

    # Doc2 inbox & open & PDF download & acknowledge
    assert len(doc2.get("/shares/inbox").json()) == 1
    assert len(doc1.get("/shares/sent").json()) == 1

    opened = doc2.post(f"/shares/{share['share_id']}/open", headers=h2)
    assert opened.status_code == 200
    assert opened.json()["snapshot"]["medical_report_id"] == report["id"]
    assert opened.json()["verification"]["cryptographic_auth"] is True

    pdf_dl = doc2.get(f"/shares/{share['share_id']}/pdf")
    assert pdf_dl.status_code == 200
    assert pdf_dl.headers["content-type"] == "application/pdf"
    assert pdf_dl.headers["x-content-type-options"] == "nosniff"
    assert pdf_dl.headers["cache-control"] == "no-store"
    assert pdf_dl.content.startswith(b"%PDF-")
    assert hashlib.sha256(pdf_dl.content).hexdigest() == report["pdf_checksum_sha256"]

    ack = doc2.post(f"/shares/{share['share_id']}/acknowledge", headers=h2)
    assert ack.status_code == 200
    assert ack.json()["status"] == "acknowledged"
    # Duplicate acknowledge is idempotent
    assert doc2.post(f"/shares/{share['share_id']}/acknowledge", headers=h2).status_code == 200


def test_kek_rotation_tampering_and_checksum_verification(tmp_path, monkeypatch):
    doc1, _, _, pat1, h1 = _register_doctor_with_patient("srot@c1.test", "Clinic Rot1")
    doc2, _, _, _, h2 = _register_doctor_with_patient("rrot@c2.test", "Clinic Rot2")
    report = _create_finalized_report(doc1, pat1, h1, tmp_path)

    share = doc1.post(
        f"/reports/{report['id']}/shares",
        headers=h1,
        json={"recipient_email": "rrot@c2.test", "idempotency_key": "rot-key-0001"},
    ).json()

    # Rotate ACTIVE_KEK_VERSION to v2 while retaining v1
    monkeypatch.setenv("AES_KEK_V2_B64", generate_key_b64())
    monkeypatch.setenv("ACTIVE_KEK_VERSION", "v2")
    assert doc2.post(f"/shares/{share['share_id']}/open", headers=h2).status_code == 200

    # Tamper encrypted PDF snapshot -> AEAD authentication fails (400)
    with get_session_factory()() as db:
        row = db.execute(select(ReportShare).where(ReportShare.report_id == share["share_id"])).scalar_one()
        storage = LocalPrivateStorage()
        orig_ct = storage.get_bytes(row.pdf_snapshot_storage_key)
        storage.put_bytes(row.pdf_snapshot_storage_key, orig_ct[:-1] + bytes([orig_ct[-1] ^ 0xFF]))
    assert doc2.get(f"/shares/{share['share_id']}/pdf").status_code == 400

    # Restore PDF ct, but tamper report_pdf_checksum_sha256 -> 500 checksum mismatch
    with get_session_factory()() as db:
        row = db.execute(select(ReportShare).where(ReportShare.report_id == share["share_id"])).scalar_one()
        LocalPrivateStorage().put_bytes(row.pdf_snapshot_storage_key, orig_ct)
        row.report_pdf_checksum_sha256 = "0" * 64
        db.commit()
    # AAD mismatch (because checksum is bound into AAD) -> 400
    assert doc2.get(f"/shares/{share['share_id']}/pdf").status_code == 400

    # Unknown KEK version -> 500
    with get_session_factory()() as db:
        row = db.execute(select(ReportShare).where(ReportShare.report_id == share["share_id"])).scalar_one()
        row.kek_version = "v99"
        db.commit()
    assert doc2.post(f"/shares/{share['share_id']}/open", headers=h2).status_code == 500


def test_sender_wide_idempotency_concurrency_and_cleanup_isolation(tmp_path, monkeypatch):
    doc1, _, _, pat1, h1 = _register_doctor_with_patient("sidem@c1.test", "Clinic Idem1")
    _, _, _, _, _ = _register_doctor_with_patient("ridem1@c2.test", "Clinic Idem2")
    _, _, _, _, _ = _register_doctor_with_patient("ridem2@c3.test", "Clinic Idem3")
    report = _create_finalized_report(doc1, pat1, h1, tmp_path)

    # Concurrent identical requests with same idempotency_key
    def _send():
        return doc1.post(
            f"/reports/{report['id']}/shares",
            headers=h1,
            json={"recipient_email": "ridem1@c2.test", "idempotency_key": "idem-sender-wide-1"},
        )

    with ThreadPoolExecutor(max_workers=3) as pool:
        resps = [f.result() for f in [pool.submit(_send) for _ in range(3)]]

    assert all(r.status_code == 201 for r in resps)
    assert len({r.json()["share_id"] for r in resps}) == 1

    # Reusing the same idempotency_key for a DIFFERENT recipient returns 409
    mismatch = doc1.post(
        f"/reports/{report['id']}/shares",
        headers=h1,
        json={"recipient_email": "ridem2@c3.test", "idempotency_key": "idem-sender-wide-1"},
    )
    assert mismatch.status_code == 409

    # Cleanup failure on DB commit error logs warning without masking original 500
    logged = []
    monkeypatch.setattr(share_service.logger, "warning", lambda msg, *a: logged.append(msg % a if a else msg))
    from sqlalchemy.orm import Session as SASession

    with monkeypatch.context() as m:
        m.setattr(LocalPrivateStorage, "delete", lambda self, k: (_ for _ in ()).throw(OSError("Delete fail")))
        m.setattr(SASession, "commit", lambda self: (_ for _ in ()).throw(RuntimeError("DB fail")))
        fail_resp = doc1.post(
            f"/reports/{report['id']}/shares",
            headers=h1,
            json={"recipient_email": "ridem2@c3.test", "idempotency_key": "idem-sender-wide-2"},
        )
        assert fail_resp.status_code == 500
    assert any("Failed to clean up orphaned share PDF snapshot" in w for w in logged)


def test_expiration_reshare_revocation_deactivation_and_audit(tmp_path):
    doc1, _, clinic1, pat1, h1 = _register_doctor_with_patient("srev@c1.test", "Clinic Rev1")
    doc2, doc2_info, _, _, h2 = _register_doctor_with_patient("rrev@c2.test", "Clinic Rev2")
    report = _create_finalized_report(doc1, pat1, h1, tmp_path)

    # Anti-enumeration: non-existent email returns generic 400
    bad_recip = doc1.post(
        f"/reports/{report['id']}/shares",
        headers=h1,
        json={"recipient_email": "nobody@nowhere.test", "idempotency_key": "enum-test-001"},
    )
    assert bad_recip.status_code == 400
    assert "Unable to share report" in bad_recip.json()["detail"]

    # Create share then expire it in DB -> recipient gets 410 Gone, and re-sharing succeeds
    s1 = doc1.post(
        f"/reports/{report['id']}/shares",
        headers=h1,
        json={"recipient_email": "rrev@c2.test", "idempotency_key": "exp-share-001"},
    ).json()
    with get_session_factory()() as db:
        row = db.execute(select(ReportShare).where(ReportShare.report_id == s1["share_id"])).scalar_one()
        row.expires_at_utc = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        db.commit()

    assert doc2.post(f"/shares/{s1['share_id']}/open", headers=h2).status_code == 410
    assert doc2.get(f"/shares/{s1['share_id']}/pdf").status_code == 410

    # Re-share to same recipient succeeds because expired share transitions to 'expired'
    s2 = doc1.post(
        f"/reports/{report['id']}/shares",
        headers=h1,
        json={"recipient_email": "rrev@c2.test", "idempotency_key": "exp-share-002"},
    )
    assert s2.status_code == 201
    s2_data = s2.json()

    # Revoke s2 -> recipient immediately gets 403 on open, pdf, acknowledge
    rev = doc1.post(
        f"/shares/{s2_data['share_id']}/revoke",
        headers=h1,
        json={"expected_version": s2_data["version"]},
    )
    assert rev.status_code == 200
    assert rev.json()["status"] == "revoked"
    assert doc2.post(f"/shares/{s2_data['share_id']}/open", headers=h2).status_code == 403
    assert doc2.get(f"/shares/{s2_data['share_id']}/pdf").status_code == 403
    assert doc2.post(f"/shares/{s2_data['share_id']}/acknowledge", headers=h2).status_code == 403

    # Deactivated doctor cannot access authenticated endpoints
    with get_session_factory()() as db:
        d2 = db.execute(select(Doctor).where(Doctor.id == doc2_info["id"])).scalar_one()
        d2.status = "inactive"
        db.commit()
    assert doc2.get("/shares/inbox").status_code == 403

    # Sender clinic membership revocation blocks creating new shares
    with get_session_factory()() as db:
        from backend.models.clinic import ClinicMembership

        mem = db.execute(select(ClinicMembership).where(ClinicMembership.clinic_id == clinic1)).scalar_one()
        mem.status = "revoked"
        db.commit()
    assert (
        doc1.post(
            f"/reports/{report['id']}/shares",
            headers=h1,
            json={"recipient_email": "rrev@c2.test", "idempotency_key": "rev-sender-003"},
        ).status_code
        == 403
    )

    with get_session_factory()() as db:
        events = {e.event_type for e in db.execute(select(AuditEvent)).scalars().all()}
        assert {"SHARE_CREATED", "SHARE_EXPIRED", "SHARE_REVOKED", "ACCESS_DENIED"}.issubset(events)


def test_alembic_0008_upgrade_and_downgrade(tmp_path):
    mig_db = tmp_path / "alembic_6b.db"
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{mig_db}")

    command.upgrade(cfg, "head")
    insp = inspect(build_engine(f"sqlite:///{mig_db}"))
    idx_names = {i["name"] for i in insp.get_indexes("report_shares")}
    assert "uq_report_shares_sender_idempotency" in idx_names
    assert "uq_report_shares_idempotency" not in idx_names

    command.downgrade(cfg, "0007_report_sharing_lifecycle")
    insp_down = inspect(build_engine(f"sqlite:///{mig_db}"))
    idx_down = {i["name"] for i in insp_down.get_indexes("report_shares")}
    assert "uq_report_shares_idempotency" in idx_down

    command.upgrade(cfg, "head")
    with build_engine(f"sqlite:///{mig_db}").connect() as conn:
        assert conn.execute(text("PRAGMA foreign_key_check")).fetchall() == []
