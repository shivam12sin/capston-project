"""
Phase 5A Tests: MedicalReport ORM Model Foundation, Relationships,
Optimistic Concurrency Version, and Alembic Migration 0005 Safety.
"""

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError

from backend.database import build_engine, get_session_factory, init_sqlalchemy_models
from backend.models.clinic import Clinic
from backend.models.doctor import Doctor
from backend.models.ecg_study import ECGStudy
from backend.models.explanation import Explanation
from backend.models.patient import Patient
from backend.models.prediction import Prediction
from backend.models.report import MedicalReport


def test_alembic_0005_preserves_legacy_medical_reports_and_foreign_keys(tmp_path):
    mig_db = tmp_path / "phase5a_mig.db"
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{mig_db}")

    command.upgrade(cfg, "0004_persistent_ai_analyses")
    eng = build_engine(f"sqlite:///{mig_db}")
    with eng.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO doctors (id, email, full_name, specialty, password_hash, created_at_utc) "
                "VALUES ('doc_5a', 'doc5a@clinic.test', 'Dr 5A', 'Cardiology', 'hash', '2026-01-01T00:00:00Z')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO clinics (id, name, join_code_hash, created_by_doctor_id, created_at_utc) "
                "VALUES ('cli_5a', 'Clinic 5A', 'jh5a', 'doc_5a', '2026-01-01T00:00:00Z')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO patients (id, clinic_id, created_by_doctor_id, patient_code, full_name, created_at_utc) "
                "VALUES ('pat_5a', 'cli_5a', 'doc_5a', 'P5A-1', 'Patient 5A', '2026-01-01T00:00:00Z')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO ecg_studies (id, patient_id, clinic_id, uploaded_by_doctor_id, record_label, "
                "sampling_rate_hz, num_samples, storage_key, checksum_sha256, created_at_utc) "
                "VALUES ('stu_5a', 'pat_5a', 'cli_5a', 'doc_5a', 'ECG 5A', 100, 1000, 'k5a', 'chk5a', '2026-01-01T00:00:00Z')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO medical_reports (id, study_id, patient_id, clinic_id, author_doctor_id, "
                "report_scope, doctor_notes, pdf_storage_key, schema_version, created_at_utc) "
                "VALUES ('rep_leg', 'stu_5a', 'pat_5a', 'cli_5a', 'doc_5a', 'summary', 'Legacy note', NULL, '2.0.0', '2026-01-01T00:00:00Z')"
            )
        )
    eng.dispose()

    # Upgrade 0004 -> 0005
    command.upgrade(cfg, "head")
    with build_engine(f"sqlite:///{mig_db}").connect() as conn:
        assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1
        assert conn.execute(text("PRAGMA foreign_key_check")).fetchall() == []
        row = conn.execute(
            text(
                "SELECT id, status, version, doctor_notes, prediction_id, clinical_interpretation "
                "FROM medical_reports WHERE id='rep_leg'"
            )
        ).fetchone()
        assert row is not None
        assert row[0] == "rep_leg"
        assert row[1] == "DRAFT"
        assert row[2] == 1
        assert row[3] == "Legacy note"
        assert row[4] is None
        assert row[5] is None

    insp = inspect(build_engine(f"sqlite:///{mig_db}"))
    cols = {c["name"] for c in insp.get_columns("medical_reports")}
    assert {
        "prediction_id",
        "explanation_id",
        "status",
        "clinical_interpretation",
        "recommendations",
        "reviewed_by_doctor_id",
        "reviewed_at_utc",
        "finalized_by_doctor_id",
        "finalized_at_utc",
        "pdf_checksum_sha256",
        "pdf_generated_at_utc",
        "version",
        "updated_at_utc",
    }.issubset(cols)
    indexes = {i["name"] for i in insp.get_indexes("medical_reports")}
    assert {"idx_medical_reports_prediction", "idx_medical_reports_study_status"}.issubset(indexes)

    # Downgrade 0005 -> 0004 and verify legacy row survives
    command.downgrade(cfg, "0004_persistent_ai_analyses")
    with build_engine(f"sqlite:///{mig_db}").connect() as conn:
        assert conn.execute(text("PRAGMA foreign_key_check")).fetchall() == []
        row_down = conn.execute(
            text("SELECT id, doctor_notes FROM medical_reports WHERE id='rep_leg'")
        ).fetchone()
        assert row_down is not None and row_down[1] == "Legacy note"

    insp_down = inspect(build_engine(f"sqlite:///{mig_db}"))
    assert "clinical_interpretation" not in {
        c["name"] for c in insp_down.get_columns("medical_reports")
    }

    # Re-upgrade 0004 -> 0005
    command.upgrade(cfg, "head")
    with build_engine(f"sqlite:///{mig_db}").connect() as conn:
        assert conn.execute(text("PRAGMA foreign_key_check")).fetchall() == []
        row_reup = conn.execute(
            text("SELECT id, status, version FROM medical_reports WHERE id='rep_leg'")
        ).fetchone()
        assert row_reup is not None and row_reup[1] == "DRAFT" and row_reup[2] == 1


def test_medical_report_defaults_relationships_version_and_constraints(tmp_path):
    db_file = tmp_path / "orm_5a.db"
    db_url = f"sqlite:///{db_file}"
    init_sqlalchemy_models(db_url)
    factory = get_session_factory(db_url)

    with factory() as db:
        doc = Doctor(
            id="doc_1",
            email="d1@clinic.test",
            full_name="Dr One",
            specialty="Cardiology",
            password_hash="hash",
        )
        cli = Clinic(id="cli_1", name="Clinic 1", join_code_hash="jh1", created_by_doctor_id="doc_1")
        pat = Patient(
            id="pat_1",
            clinic_id="cli_1",
            created_by_doctor_id="doc_1",
            patient_code="P-1",
            full_name="Patient One",
        )
        stu = ECGStudy(
            id="stu_1",
            patient_id="pat_1",
            clinic_id="cli_1",
            uploaded_by_doctor_id="doc_1",
            record_label="Resting 12-Lead",
            storage_key="k1",
            checksum_sha256="chk1",
        )
        pred = Prediction(
            id="pred_1",
            study_id="stu_1",
            patient_id="pat_1",
            clinic_id="cli_1",
            requested_by_doctor_id="doc_1",
            status="COMPLETED",
            predicted_class="NORM",
        )
        exp = Explanation(
            id="exp_1",
            prediction_id="pred_1",
            target_class="NORM",
            heatmap_storage_key="hk1",
            peak_activation_time_s=1.25,
            top_leads_json="[]",
        )
        db.add(doc)
        db.flush()
        db.add(cli)
        db.flush()
        db.add(pat)
        db.flush()
        db.add(stu)
        db.flush()
        db.add(pred)
        db.flush()
        db.add(exp)
        db.commit()

        rep = MedicalReport(
            id="rep_1",
            study_id="stu_1",
            patient_id="pat_1",
            clinic_id="cli_1",
            author_doctor_id="doc_1",
            prediction_id="pred_1",
            explanation_id="exp_1",
            report_scope="full_explainable",
            clinical_interpretation="Sinus rhythm within normal limits.",
            recommendations="Routine follow-up.",
        )
        db.add(rep)
        db.commit()

    # Reload in fresh session to verify defaults, relationships, and version persistence
    with factory() as db:
        loaded = db.execute(select(MedicalReport).where(MedicalReport.id == "rep_1")).scalar_one()
        assert loaded.status == "DRAFT"
        assert loaded.version == 1
        assert loaded.schema_version == "2.0.0"
        assert loaded.prediction.id == "pred_1"
        assert loaded.explanation.id == "exp_1"
        assert loaded.study.id == "stu_1"
        assert loaded.patient.id == "pat_1"
        assert loaded.clinic.id == "cli_1"
        assert loaded.author_doctor.id == "doc_1"

        loaded.status = "REVIEWED"
        loaded.reviewed_by_doctor_id = "doc_1"
        db.commit()

    with factory() as db:
        reloaded = db.execute(select(MedicalReport).where(MedicalReport.id == "rep_1")).scalar_one()
        assert reloaded.status == "REVIEWED"
        assert reloaded.version == 2
        assert reloaded.reviewed_by_doctor.id == "doc_1"

        # Invalid status rejected by CheckConstraint
        bad_status = MedicalReport(
            id="rep_bad_status",
            study_id="stu_1",
            patient_id="pat_1",
            clinic_id="cli_1",
            author_doctor_id="doc_1",
            prediction_id="pred_1",
            status="INVALID_STATE",
            report_scope="summary",
        )
        db.add(bad_status)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        # Invalid prediction_id rejected by FK
        bad_fk = MedicalReport(
            id="rep_bad_fk",
            study_id="stu_1",
            patient_id="pat_1",
            clinic_id="cli_1",
            author_doctor_id="doc_1",
            prediction_id="nonexistent_pred",
            status="DRAFT",
            report_scope="summary",
        )
        db.add(bad_fk)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


def test_medical_report_optimistic_concurrency_raises_stale_data_error(tmp_path):
    from sqlalchemy.orm.exc import StaleDataError

    db_file = tmp_path / "occ_5a.db"
    db_url = f"sqlite:///{db_file}"
    init_sqlalchemy_models(db_url)
    factory = get_session_factory(db_url)

    with factory() as db:
        doc = Doctor(
            id="doc_occ",
            email="occ@clinic.test",
            full_name="Dr OCC",
            specialty="Cardiology",
            password_hash="hash",
        )
        cli = Clinic(id="cli_occ", name="Clinic OCC", join_code_hash="jhocc", created_by_doctor_id="doc_occ")
        pat = Patient(
            id="pat_occ",
            clinic_id="cli_occ",
            created_by_doctor_id="doc_occ",
            patient_code="P-OCC",
            full_name="Patient OCC",
        )
        stu = ECGStudy(
            id="stu_occ",
            patient_id="pat_occ",
            clinic_id="cli_occ",
            uploaded_by_doctor_id="doc_occ",
            record_label="ECG OCC",
            storage_key="kocc",
            checksum_sha256="chkocc",
        )
        pred = Prediction(
            id="pred_occ",
            study_id="stu_occ",
            patient_id="pat_occ",
            clinic_id="cli_occ",
            requested_by_doctor_id="doc_occ",
            status="COMPLETED",
            predicted_class="NORM",
        )
        rep = MedicalReport(
            id="rep_occ",
            study_id="stu_occ",
            patient_id="pat_occ",
            clinic_id="cli_occ",
            author_doctor_id="doc_occ",
            prediction_id="pred_occ",
            report_scope="summary",
            clinical_interpretation="Initial draft.",
        )
        db.add(doc)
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

    # Session A and Session B both load version 1 concurrently
    with factory() as session_a, factory() as session_b:
        rep_a = session_a.execute(select(MedicalReport).where(MedicalReport.id == "rep_occ")).scalar_one()
        rep_b = session_b.execute(select(MedicalReport).where(MedicalReport.id == "rep_occ")).scalar_one()
        assert rep_a.version == 1
        assert rep_b.version == 1

        # Session A updates and commits -> version automatically increments to 2
        rep_a.clinical_interpretation = "Updated by Session A."
        session_a.commit()
        assert rep_a.version == 2

        # Session B attempts update with stale version 1 -> StaleDataError
        rep_b.clinical_interpretation = "Conflicting update by Session B."
        with pytest.raises(StaleDataError):
            session_b.commit()
        session_b.rollback()
