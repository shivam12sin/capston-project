"""
Phase 3 Tests: Clinic Management, Role Enforcement, Patient CRUD, Soft Archiving,
Clinic Isolation, IDOR Protection, Membership Revocation, Search/Pagination, and Alembic 0002.
"""

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import inspect

from backend.app import app
from backend.database import build_engine, init_db
from backend.security.rate_limit import auth_rate_limiter
from ml.security.encryption import generate_key_b64


@pytest.fixture(autouse=True)
def isolated_phase3_env(tmp_path, monkeypatch):
    db_file = tmp_path / "phase3_clinics.db"
    monkeypatch.setenv("SQLITE_DB_PATH", str(db_file))
    monkeypatch.setenv("AES_KEY_B64", generate_key_b64())
    monkeypatch.setenv("AUTH_RATE_LIMIT_MAX", "50")
    auth_rate_limiter.reset()
    init_db(str(db_file))
    yield db_file
    auth_rate_limiter.reset()


def _register_client(email: str, full_name: str):
    c = TestClient(app)
    resp = c.post(
        "/auth/register",
        json={
            "email": email,
            "full_name": full_name,
            "specialty": "Cardiology",
            "password": "ClinicPass123",
            "confirm_password": "ClinicPass123",
        },
    )
    assert resp.status_code == 201, resp.text
    csrf = c.cookies.get("ecg_csrf")
    return c, resp.json()["doctor"], {"X-CSRF-Token": csrf}


def test_unauthenticated_cannot_access_clinics_or_patients():
    anon = TestClient(app)
    assert anon.get("/clinics").status_code == 401
    assert anon.post("/clinics", json={"name": "Anon Clinic"}).status_code == 401
    assert anon.get("/clinics/fake-id/patients").status_code == 401
    assert anon.get("/patients/fake-id").status_code == 401


def test_clinic_creation_roles_and_owner_protection():
    c_owner, doc_owner, h_owner = _register_client("owner@clinic.test", "Dr. Owner")
    c_admin, doc_admin, h_admin = _register_client("admin@clinic.test", "Dr. Admin")
    c_doc, doc_member, h_doc = _register_client("doc@clinic.test", "Dr. Member")

    # Owner creates clinic
    create = c_owner.post("/clinics", headers=h_owner, json={"name": "Heart Center", "description": "Main"})
    assert create.status_code == 201
    clinic = create.json()
    assert clinic["my_role"] == "OWNER"
    cid = clinic["id"]

    # Owner adds ADMIN and DOCTOR
    add_admin = c_owner.post(
        f"/clinics/{cid}/members",
        headers=h_owner,
        json={"email": doc_admin["email"], "role": "ADMIN"},
    )
    assert add_admin.status_code == 201
    assert add_admin.json()["role"] == "ADMIN"

    add_doc = c_owner.post(
        f"/clinics/{cid}/members",
        headers=h_owner,
        json={"email": doc_member["email"], "role": "DOCTOR"},
    )
    assert add_doc.status_code == 201

    # DOCTOR cannot update clinic or add/remove members
    assert c_doc.patch(f"/clinics/{cid}", headers=h_doc, json={"name": "Hijacked"}).status_code == 403
    assert c_doc.post(
        f"/clinics/{cid}/members",
        headers=h_doc,
        json={"email": "someone@x.test", "role": "DOCTOR"},
    ).status_code == 403

    # ADMIN can update clinic, but CANNOT remove OWNER or add ADMIN
    assert c_admin.patch(f"/clinics/{cid}", headers=h_admin, json={"name": "Heart Center East"}).status_code == 200
    assert c_admin.delete(f"/clinics/{cid}/members/{doc_owner['id']}", headers=h_admin).status_code == 403
    assert c_admin.post(
        f"/clinics/{cid}/members",
        headers=h_admin,
        json={"email": "another@x.test", "role": "ADMIN"},
    ).status_code == 403

    # Even OWNER cannot remove self (OWNER) via ordinary removal
    assert c_owner.delete(f"/clinics/{cid}/members/{doc_owner['id']}", headers=h_owner).status_code == 403


def test_patient_crud_archiving_search_and_pagination():
    c_owner, _, h_owner = _register_client("p_owner@clinic.test", "Dr. Owner")
    c_doc, doc_member, h_doc = _register_client("p_doc@clinic.test", "Dr. Member")

    cid = c_owner.post("/clinics", headers=h_owner, json={"name": "City ECG"}).json()["id"]
    c_owner.post(f"/clinics/{cid}/members", headers=h_owner, json={"email": doc_member["email"], "role": "DOCTOR"})

    # Register 3 patients
    p1 = c_doc.post(
        f"/clinics/{cid}/patients",
        headers=h_doc,
        json={"patient_code": "PT-001", "full_name": "Alice Walker", "sex": "Female"},
    )
    assert p1.status_code == 201
    p1_id = p1.json()["id"]

    # Duplicate patient_code in same clinic -> 409
    dup = c_doc.post(
        f"/clinics/{cid}/patients",
        headers=h_doc,
        json={"patient_code": "PT-001", "full_name": "Duplicate"},
    )
    assert dup.status_code == 409

    c_doc.post(f"/clinics/{cid}/patients", headers=h_doc, json={"patient_code": "PT-002", "full_name": "Bob Stone"})
    c_doc.post(f"/clinics/{cid}/patients", headers=h_doc, json={"patient_code": "PT-003", "full_name": "Clara Stone"})

    # Search by name and by code
    s_name = c_doc.get(f"/clinics/{cid}/patients?q=Stone").json()
    assert s_name["total"] == 2
    s_code = c_doc.get(f"/clinics/{cid}/patients?q=PT-001").json()
    assert s_code["total"] == 1
    assert s_code["items"][0]["full_name"] == "Alice Walker"

    # Pagination
    page1 = c_doc.get(f"/clinics/{cid}/patients?page=1&page_size=2").json()
    page2 = c_doc.get(f"/clinics/{cid}/patients?page=2&page_size=2").json()
    assert page1["total"] == 3
    assert len(page1["items"]) == 2
    assert len(page2["items"]) == 1

    # Update patient
    upd = c_doc.patch(f"/patients/{p1_id}", headers=h_doc, json={"notes": "Updated chart note"})
    assert upd.status_code == 200
    assert upd.json()["notes"] == "Updated chart note"

    # DOCTOR cannot archive; OWNER can soft-archive
    assert c_doc.post(f"/patients/{p1_id}/archive", headers=h_doc).status_code == 403
    arch = c_owner.post(f"/patients/{p1_id}/archive", headers=h_owner)
    assert arch.status_code == 200
    assert arch.json()["is_archived"] is True

    # Default listing excludes archived; include_archived=true includes it
    active_list = c_doc.get(f"/clinics/{cid}/patients").json()
    assert active_list["total"] == 2
    all_list = c_doc.get(f"/clinics/{cid}/patients?include_archived=true").json()
    assert all_list["total"] == 3


def test_clinic_isolation_idor_and_membership_revocation():
    c_a, doc_a, h_a = _register_client("iso_a@clinic.test", "Dr. A")
    c_b, doc_b, h_b = _register_client("iso_b@clinic.test", "Dr. B")

    clinic_a = c_a.post("/clinics", headers=h_a, json={"name": "Clinic A"}).json()["id"]
    clinic_b = c_b.post("/clinics", headers=h_b, json={"name": "Clinic B"}).json()["id"]

    pat_b = c_b.post(
        f"/clinics/{clinic_b}/patients",
        headers=h_b,
        json={"patient_code": "B-100", "full_name": "Clinic B Patient"},
    ).json()["id"]

    # Doctor A cannot access Clinic B or guess Patient B's ID (403)
    assert c_a.get(f"/clinics/{clinic_b}").status_code == 403
    assert c_a.get(f"/clinics/{clinic_b}/patients").status_code == 403
    assert c_a.get(f"/patients/{pat_b}").status_code == 403
    assert c_a.patch(f"/patients/{pat_b}", headers=h_a, json={"full_name": "Tampered"}).status_code == 403
    assert c_a.post(f"/patients/{pat_b}/archive", headers=h_a).status_code == 403

    # Add Doctor A to Clinic B -> Doctor A can access Patient B
    c_b.post(f"/clinics/{clinic_b}/members", headers=h_b, json={"email": doc_a["email"], "role": "DOCTOR"})
    assert c_a.get(f"/patients/{pat_b}").status_code == 200

    # Remove Doctor A -> Doctor A immediately loses access to Clinic B and Patient B
    rem = c_b.delete(f"/clinics/{clinic_b}/members/{doc_a['id']}", headers=h_b)
    assert rem.status_code == 200
    assert c_a.get(f"/clinics/{clinic_b}/patients").status_code == 403
    assert c_a.get(f"/patients/{pat_b}").status_code == 403


def test_alembic_0002_upgrade_downgrade_compatibility(tmp_path):
    db_file = tmp_path / "alembic_0002.db"
    db_url = f"sqlite:///{db_file}"
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(cfg, "0001_initial_foundation")
    command.upgrade(cfg, "head")

    engine = build_engine(db_url)
    insp = inspect(engine)
    patient_cols = {c["name"] for c in insp.get_columns("patients")}
    clinic_cols = {c["name"] for c in insp.get_columns("clinics")}
    assert {"is_archived", "archived_at_utc", "updated_at_utc"}.issubset(patient_cols)
    assert {"description", "updated_at_utc"}.issubset(clinic_cols)
    engine.dispose()

    command.downgrade(cfg, "0001_initial_foundation")
    engine = build_engine(db_url)
    patient_cols_down = {c["name"] for c in inspect(engine).get_columns("patients")}
    assert "is_archived" not in patient_cols_down
    engine.dispose()


def test_archived_patient_cannot_be_edited_and_admin_cannot_remove_admin(isolated_phase3_env):
    from backend.database import get_connection

    c_owner, doc_owner, h_owner = _register_client("r_owner@clinic.test", "Dr. Owner")
    c_admin1, doc_admin1, h_admin1 = _register_client("r_adm1@clinic.test", "Dr. Admin1")
    c_admin2, doc_admin2, h_admin2 = _register_client("r_adm2@clinic.test", "Dr. Admin2")

    cid = c_owner.post("/clinics", headers=h_owner, json={"name": "Integrity Clinic"}).json()["id"]
    c_owner.post(f"/clinics/{cid}/members", headers=h_owner, json={"email": doc_admin1["email"], "role": "ADMIN"})
    c_owner.post(f"/clinics/{cid}/members", headers=h_owner, json={"email": doc_admin2["email"], "role": "ADMIN"})

    # ADMIN cannot remove another ADMIN or themselves
    assert c_admin1.delete(f"/clinics/{cid}/members/{doc_admin2['id']}", headers=h_admin1).status_code == 403
    assert c_admin1.delete(f"/clinics/{cid}/members/{doc_admin1['id']}", headers=h_admin1).status_code == 403
    # Active member cannot be re-added with a higher role (self role-escalation blocked)
    assert c_admin1.post(
        f"/clinics/{cid}/members",
        headers=h_admin1,
        json={"email": doc_admin1["email"], "role": "OWNER"},
    ).status_code == 400
    assert c_owner.post(
        f"/clinics/{cid}/members",
        headers=h_owner,
        json={"email": doc_admin1["email"], "role": "ADMIN"},
    ).status_code == 409

    # Register and archive patient -> read allowed, update blocked (409)
    p = c_admin1.post(
        f"/clinics/{cid}/patients",
        headers=h_admin1,
        json={"patient_code": "ARCH-1", "full_name": "Secret Patient Name", "notes": "Sensitive Note"},
    ).json()
    assert c_admin1.post(f"/patients/{p['id']}/archive", headers=h_admin1).status_code == 200
    assert c_admin1.get(f"/patients/{p['id']}").status_code == 200
    assert c_admin1.patch(f"/patients/{p['id']}", headers=h_admin1, json={"notes": "Mutated"}).status_code == 409

    # Audit events cover operations and contain zero patient PII
    with get_connection(str(isolated_phase3_env)) as conn:
        rows = conn.execute("SELECT event_type, detail FROM audit_events").fetchall()
    events = {r["event_type"] for r in rows}
    assert {"CLINIC_CREATED", "CLINIC_MEMBER_ADDED", "ACCESS_DENIED", "PATIENT_CREATED", "PATIENT_ARCHIVED"}.issubset(events)
    for r in rows:
        detail = r["detail"] or ""
        assert "Secret Patient Name" not in detail
        assert "Sensitive Note" not in detail


def test_concurrent_duplicate_patient_code_and_migration_data_preservation(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    import sqlite3
    from datetime import datetime, timezone

    c_owner, _, h_owner = _register_client("conc_own@clinic.test", "Dr. Conc")
    cid = c_owner.post("/clinics", headers=h_owner, json={"name": "Concurrent Clinic"}).json()["id"]

    def _create_dup():
        return c_owner.post(
            f"/clinics/{cid}/patients",
            headers=h_owner,
            json={"patient_code": "DUP-99", "full_name": "Concurrent Patient"},
        ).status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        codes = list(pool.map(lambda _: _create_dup(), range(4)))
    assert codes.count(201) == 1
    assert codes.count(409) == 3

    # Verify Alembic 0001 -> 0002 preserves existing clinic and patient rows
    db_file = tmp_path / "preserve_0002.db"
    db_url = f"sqlite:///{db_file}"
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "0001_initial_foundation")

    now_utc = datetime.now(timezone.utc).isoformat()
    conn = sqlite3.connect(str(db_file))
    try:
        with conn:
            conn.execute(
                "INSERT INTO doctors (id, email, full_name, specialty, password_hash, created_at_utc) VALUES (?, ?, ?, ?, ?, ?)",
                ("d1", "mig@clinic.test", "Dr. Mig", "Cardiology", "hash", now_utc),
            )
            conn.execute(
                "INSERT INTO clinics (id, name, join_code_hash, created_by_doctor_id, created_at_utc) VALUES (?, ?, ?, ?, ?)",
                ("c1", "Legacy Clinic", "jhash", "d1", now_utc),
            )
            conn.execute(
                "INSERT INTO patients (id, clinic_id, created_by_doctor_id, patient_code, full_name, created_at_utc) VALUES (?, ?, ?, ?, ?, ?)",
                ("p1", "c1", "d1", "LEG-1", "Legacy Patient", now_utc),
            )
    finally:
        conn.close()

    command.upgrade(cfg, "head")
    conn = sqlite3.connect(str(db_file))
    try:
        prow = conn.execute("SELECT full_name, is_archived FROM patients WHERE id = 'p1'").fetchone()
        assert prow[0] == "Legacy Patient"
        assert prow[1] in (0, False)
    finally:
        conn.close()
