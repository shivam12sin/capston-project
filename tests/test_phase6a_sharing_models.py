"""
Phase 6A Tests: Doctor Status Lifecycle, ReportShare Model & Constraints,
Optimistic Locking (version_id_col), Alembic Migration 0007 Safety, and
Versioned KEK Keyring / DEK Wrapping.
"""

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from backend.database import build_engine, get_session_factory, init_sqlalchemy_models
from backend.models.clinic import Clinic
from backend.models.doctor import Doctor
from backend.models.ecg_study import ECGStudy
from backend.models.patient import Patient
from backend.models.prediction import Prediction
from backend.models.report import MedicalReport
from backend.models.sharing import ReportShare
from backend.security.keyring import (
    generate_dek,
    get_active_kek,
    get_kek,
    load_keyring,
    rewrap_dek,
    unwrap_dek,
    wrap_dek,
)
from ml.security.encryption import AuthenticationError, KeyConfigError, generate_key_b64


def test_alembic_0007_preserves_doctors_and_report_shares(tmp_path):
    mig_db = tmp_path / "phase6a_mig.db"
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{mig_db}")

    command.upgrade(cfg, "0006_unique_report_per_prediction")
    eng = build_engine(f"sqlite:///{mig_db}")
    with eng.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO doctors (id, email, full_name, specialty, password_hash, created_at_utc) "
                "VALUES ('doc_s6a', 's6a@clinic.test', 'Dr Sender', 'Cardiology', 'hash', '2026-01-01T00:00:00Z')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO doctors (id, email, full_name, specialty, password_hash, created_at_utc) "
                "VALUES ('doc_r6a', 'r6a@clinic.test', 'Dr Recip', 'Cardiology', 'hash', '2026-01-01T00:00:00Z')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO report_shares (report_id, medical_report_id, sender_doctor_id, recipient_doctor_id, "
                "wrapped_dek_b64, nonce_b64, ciphertext_b64, aad_b64, status, sent_at_utc) "
                "VALUES ('shr_leg', NULL, 'doc_s6a', 'doc_r6a', 'wdek', 'non', 'ct', 'aad', 'sent', '2026-01-01T00:00:00Z')"
            )
        )
    eng.dispose()

    # Upgrade 0006 -> 0007
    command.upgrade(cfg, "0007_report_sharing_lifecycle")
    with build_engine(f"sqlite:///{mig_db}").connect() as conn:
        assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1
        assert conn.execute(text("PRAGMA foreign_key_check")).fetchall() == []
        doc_row = conn.execute(
            text("SELECT id, status, deactivated_at_utc FROM doctors WHERE id='doc_s6a'")
        ).fetchone()
        assert doc_row is not None and doc_row[1] == "active" and doc_row[2] is None

        shr_row = conn.execute(
            text("SELECT report_id, kek_version, include_pdf, version FROM report_shares WHERE report_id='shr_leg'")
        ).fetchone()
        assert shr_row is not None and shr_row[1] == "v1" and shr_row[2] == 1 and shr_row[3] == 1

    insp = inspect(build_engine(f"sqlite:///{mig_db}"))
    assert {"status", "deactivated_at_utc"}.issubset({c["name"] for c in insp.get_columns("doctors")})
    share_cols = {c["name"] for c in insp.get_columns("report_shares")}
    assert {
        "source_clinic_id",
        "kek_version",
        "report_version_snapshot",
        "report_pdf_checksum_sha256",
        "pdf_snapshot_storage_key",
        "pdf_nonce_b64",
        "share_note",
        "include_pdf",
        "idempotency_key",
        "request_hash",
        "expires_at_utc",
        "revoked_at_utc",
        "revoked_by_doctor_id",
        "last_accessed_at_utc",
        "version",
    }.issubset(share_cols)
    share_indexes = {i["name"] for i in insp.get_indexes("report_shares")}
    assert {
        "idx_report_shares_medical_report",
        "uq_report_shares_idempotency",
        "uq_report_shares_active_recipient",
    }.issubset(share_indexes)

    # Downgrade 0007 -> 0006 preserves legacy rows
    command.downgrade(cfg, "0006_unique_report_per_prediction")
    with build_engine(f"sqlite:///{mig_db}").connect() as conn:
        assert conn.execute(text("PRAGMA foreign_key_check")).fetchall() == []
        assert (
            conn.execute(text("SELECT report_id FROM report_shares WHERE report_id='shr_leg'")).fetchone()
            is not None
        )

    # Re-upgrade 0006 -> 0007
    command.upgrade(cfg, "0007_report_sharing_lifecycle")
    with build_engine(f"sqlite:///{mig_db}").connect() as conn:
        assert conn.execute(text("PRAGMA foreign_key_check")).fetchall() == []
        assert (
            conn.execute(text("SELECT kek_version FROM report_shares WHERE report_id='shr_leg'")).fetchone()[0]
            == "v1"
        )


def test_report_share_constraints_idempotency_and_optimistic_locking(tmp_path):
    db_file = tmp_path / "orm_6a.db"
    db_url = f"sqlite:///{db_file}"
    init_sqlalchemy_models(db_url)
    factory = get_session_factory(db_url)

    with factory() as db:
        d1 = Doctor(id="d_s", email="s@c.test", full_name="Sender", password_hash="h")
        d2 = Doctor(id="d_r", email="r@c.test", full_name="Recip", password_hash="h")
        cli = Clinic(id="c_6a", name="Clinic 6A", join_code_hash="jh6a", created_by_doctor_id="d_s")
        pat = Patient(id="p_6a", clinic_id="c_6a", created_by_doctor_id="d_s", patient_code="P6A", full_name="Pat")
        stu = ECGStudy(
            id="s_6a",
            patient_id="p_6a",
            clinic_id="c_6a",
            uploaded_by_doctor_id="d_s",
            record_label="ECG 6A",
            storage_key="k6a",
            checksum_sha256="chk6a",
        )
        pred = Prediction(id="pr_6a", study_id="s_6a", patient_id="p_6a", clinic_id="c_6a", status="COMPLETED")
        rep = MedicalReport(
            id="rep_6a",
            study_id="s_6a",
            patient_id="p_6a",
            clinic_id="c_6a",
            author_doctor_id="d_s",
            prediction_id="pr_6a",
            status="FINALIZED",
            report_scope="full_explainable",
        )
        db.add(d1)
        db.flush()
        db.add(d2)
        db.flush()
        db.add(cli)
        db.flush()
        db.add(pat)
        db.flush()
        db.add(stu)
        db.flush()
        db.add(pred)
        db.flush()
        db.add(rep)
        db.commit()

        # Invalid doctor status rejected
        db.add(Doctor(id="d_bad", email="bad@c.test", full_name="Bad", password_hash="h", status="suspended"))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        # Valid active share
        s1 = ReportShare(
            report_id="shr_1",
            medical_report_id="rep_6a",
            source_clinic_id="c_6a",
            sender_doctor_id="d_s",
            recipient_doctor_id="d_r",
            wrapped_dek_b64="w1",
            nonce_b64="n1",
            ciphertext_b64="c1",
            aad_b64="a1",
            idempotency_key="idem-1",
            request_hash="req-hash-1",
        )
        db.add(s1)
        db.commit()

        # Duplicate active share for same (medical_report_id, recipient_doctor_id) rejected
        db.add(
            ReportShare(
                report_id="shr_2",
                medical_report_id="rep_6a",
                source_clinic_id="c_6a",
                sender_doctor_id="d_s",
                recipient_doctor_id="d_r",
                wrapped_dek_b64="w2",
                nonce_b64="n2",
                ciphertext_b64="c2",
                aad_b64="a2",
                idempotency_key="idem-2",
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        # Revoke shr_1 -> new share with DIFFERENT idempotency_key is allowed,
        # but reusing idem-1 is STILL blocked by uq_report_shares_idempotency
        row = db.execute(select(ReportShare).where(ReportShare.report_id == "shr_1")).scalar_one()
        row.status = "revoked"
        db.commit()
        assert row.version == 2

        db.add(
            ReportShare(
                report_id="shr_dup_idem",
                medical_report_id="rep_6a",
                source_clinic_id="c_6a",
                sender_doctor_id="d_s",
                recipient_doctor_id="d_r",
                wrapped_dek_b64="w",
                nonce_b64="n",
                ciphertext_b64="c",
                aad_b64="a",
                idempotency_key="idem-1",
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        # New share with fresh idempotency_key succeeds after revocation
        db.add(
            ReportShare(
                report_id="shr_3",
                medical_report_id="rep_6a",
                source_clinic_id="c_6a",
                sender_doctor_id="d_s",
                recipient_doctor_id="d_r",
                wrapped_dek_b64="w3",
                nonce_b64="n3",
                ciphertext_b64="c3",
                aad_b64="a3",
                idempotency_key="idem-3",
            )
        )
        db.commit()

    # Optimistic locking (version_id_col) across two concurrent sessions
    with factory() as sa, factory() as sb:
        ra = sa.execute(select(ReportShare).where(ReportShare.report_id == "shr_3")).scalar_one()
        rb = sb.execute(select(ReportShare).where(ReportShare.report_id == "shr_3")).scalar_one()
        assert ra.version == 1 and rb.version == 1

        ra.status = "acknowledged"
        sa.commit()
        assert ra.version == 2

        rb.status = "revoked"
        with pytest.raises(StaleDataError):
            sb.commit()
        sb.rollback()


def test_keyring_backward_compatibility_rotation_and_tamper_detection(monkeypatch):
    k1 = generate_key_b64()
    k2 = generate_key_b64()
    k3 = generate_key_b64()

    # Legacy single-key AES_KEY_B64 maps to v1
    monkeypatch.setenv("AES_KEY_B64", k1)
    monkeypatch.delenv("AES_KEYRING_JSON", raising=False)
    monkeypatch.setenv("ACTIVE_KEK_VERSION", "v1")
    ver, key_bytes = get_active_kek()
    assert ver == "v1"
    assert len(key_bytes) == 32

    dek = generate_dek()
    used_ver, wrapped_v1 = wrap_dek(dek, share_id="shr_abc")
    assert used_ver == "v1"
    assert unwrap_dek(wrapped_v1, share_id="shr_abc", kek_version="v1") == dek

    # Wrong share_id or tampered wrapped envelope rejected
    with pytest.raises(AuthenticationError):
        unwrap_dek(wrapped_v1, share_id="shr_other", kek_version="v1")

    # Routine rotation: add v2 via AES_KEK_V2_B64 and switch ACTIVE_KEK_VERSION=v2
    monkeypatch.setenv("AES_KEK_V2_B64", k2)
    monkeypatch.setenv("ACTIVE_KEK_VERSION", "v2")
    assert get_active_kek()[0] == "v2"
    # Existing v1 share still unwraps seamlessly
    assert unwrap_dek(wrapped_v1, share_id="shr_abc", kek_version="v1") == dek

    # Re-wrap v1 -> v2
    new_ver, wrapped_v2 = rewrap_dek(
        wrapped_v1, share_id="shr_abc", old_kek_version="v1", new_kek_version="v2"
    )
    assert new_ver == "v2"
    assert unwrap_dek(wrapped_v2, share_id="shr_abc", kek_version="v2") == dek

    # AES_KEYRING_JSON support + missing/compromised KEK version rejected
    monkeypatch.setenv("AES_KEYRING_JSON", f'{{"v3": "{k3}"}}')
    monkeypatch.setenv("ACTIVE_KEK_VERSION", "v3")
    ring = load_keyring()
    assert {"v1", "v2", "v3"}.issubset(ring.keys())
    with pytest.raises(KeyConfigError):
        get_kek("v99")

    # Invalid key length rejected
    monkeypatch.setenv("AES_KEY_B64", "c2hvcnQ=")
    monkeypatch.delenv("AES_KEYRING_JSON", raising=False)
    monkeypatch.delenv("AES_KEK_V2_B64", raising=False)
    with pytest.raises(KeyConfigError):
        load_keyring()
