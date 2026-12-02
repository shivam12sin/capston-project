"""
Integration and Security Tests for Multi-Doctor Encrypted Report Sharing.
"""

import base64
import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from backend.app import app
from backend.auth import hash_password, hash_token, verify_password
from backend.database import get_connection, init_db
from backend.security.rate_limit import auth_rate_limiter
from ml.security.encryption import generate_key_b64
from ml.security.replay_protection import global_replay_cache
from ml.security.report_schema import build_report

client = TestClient(app)


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    """Use an isolated temporary SQLite DB, fresh AES key, and clean replay cache per test."""
    db_file = tmp_path / "test_ecg_sharing.db"
    monkeypatch.setenv("SQLITE_DB_PATH", str(db_file))
    monkeypatch.setenv("AES_KEY_B64", generate_key_b64())
    auth_rate_limiter.reset()
    global_replay_cache.reset()
    init_db(str(db_file))
    yield db_file
    auth_rate_limiter.reset()
    global_replay_cache.reset()


def _register_doctor(email: str, full_name: str, specialty: str = "Cardiology", password: str = "StrongPass123!"):
    resp = client.post(
        "/auth/register",
        json={
            "email": email,
            "full_name": full_name,
            "specialty": specialty,
            "password": password,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _auth_header(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _make_report(record_id: str = "PTB-XL-VAL-08", report_id: str | None = None) -> dict:
    return build_report(
        report_id=report_id or str(uuid.uuid4()),
        record_id=record_id,
        probabilities={"NORM": 0.12, "MI": 0.81, "STTC": 0.04, "CD": 0.02, "HYP": 0.01},
        predictions={"NORM": False, "MI": True, "STTC": False, "CD": False, "HYP": False},
        model_name="Baseline 1D CNN",
        checkpoint_id="baseline_1dcnn_best.pt",
        calibrated=True,
        temperature=1.113,
        decision_threshold=0.5,
    ).model_dump()


def test_password_hashing_uses_pbkdf2_600k_and_unique_salt():
    h1 = hash_password("MySecretPass99!")
    h2 = hash_password("MySecretPass99!")
    assert h1 != h2
    assert h1.startswith("pbkdf2_sha256$600000$")
    assert verify_password("MySecretPass99!", h1)
    assert not verify_password("WrongPass99!", h1)


def test_register_duplicate_email_rejected_and_no_secrets_leaked():
    reg = _register_doctor("doc.a@hospital.test", "Dr. Alice")
    assert "token" in reg
    assert "password_hash" not in reg["doctor"]
    assert "password" not in reg["doctor"]

    dup = client.post(
        "/auth/register",
        json={
            "email": "DOC.A@hospital.test",
            "full_name": "Dr. Alice Clone",
            "specialty": "Cardiology",
            "password": "AnotherPassword1!",
        },
    )
    assert dup.status_code == 409


def test_login_logout_and_revoked_expired_session_rejection(isolated_env):
    _register_doctor("doc.login@hospital.test", "Dr. Login", password="ValidPassword123")
    login_resp = client.post(
        "/auth/login",
        json={"email": "doc.login@hospital.test", "password": "ValidPassword123"},
    )
    assert login_resp.status_code == 200
    token = login_resp.json()["token"]

    me_resp = client.get("/auth/me", headers=_auth_header(token))
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "doc.login@hospital.test"

    # Logout revokes session
    logout_resp = client.post("/auth/logout", headers=_auth_header(token))
    assert logout_resp.status_code == 200

    me_after = client.get("/auth/me", headers=_auth_header(token))
    assert me_after.status_code == 401

    # Expired session token is also rejected
    login2 = client.post(
        "/auth/login",
        json={"email": "doc.login@hospital.test", "password": "ValidPassword123"},
    )
    token2 = login2.json()["token"]
    expired_ts = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    with get_connection(str(isolated_env)) as conn:
        with conn:
            conn.execute(
                "UPDATE sessions SET expires_at_utc = ? WHERE token_hash = ?",
                (expired_ts, hash_token(token2)),
            )

    me_expired = client.get("/auth/me", headers=_auth_header(token2))
    assert me_expired.status_code == 401


def test_doctor_directory_lists_registered_doctors_without_hashes():
    doc_a = _register_doctor("a@hosp.test", "Dr. A")
    _register_doctor("b@hosp.test", "Dr. B")

    resp = client.get("/doctors", headers=_auth_header(doc_a["token"]))
    assert resp.status_code == 200
    docs = resp.json()
    assert len(docs) == 2
    for d in docs:
        assert "password_hash" not in d
        assert "token_hash" not in d


def test_end_to_end_sharing_isolation_acknowledge_and_audit(isolated_env):
    doc_a = _register_doctor("sender@hosp.test", "Dr. Sender")
    doc_b = _register_doctor("recipient@hosp.test", "Dr. Recipient")
    doc_c = _register_doctor("other@hosp.test", "Dr. Third")

    report = _make_report()
    send_resp = client.post(
        "/sharing/send",
        headers=_auth_header(doc_a["token"]),
        json={"recipient_doctor_id": doc_b["doctor"]["id"], "report": report},
    )
    assert send_resp.status_code == 201, send_resp.text
    sent_summary = send_resp.json()
    report_id = sent_summary["report_id"]
    assert sent_summary["status"] == "sent"

    # Verify DB stores ciphertext, not plaintext
    with get_connection(str(isolated_env)) as conn:
        row = conn.execute("SELECT * FROM encrypted_reports WHERE report_id = ?", (report_id,)).fetchone()
        assert row is not None
        assert "0.81" not in row["ciphertext_b64"]
        assert "Baseline 1D CNN" not in row["ciphertext_b64"]

    # Inbox isolation
    assert len(client.get("/sharing/inbox", headers=_auth_header(doc_b["token"])).json()) == 1
    assert len(client.get("/sharing/inbox", headers=_auth_header(doc_a["token"])).json()) == 0
    assert len(client.get("/sharing/inbox", headers=_auth_header(doc_c["token"])).json()) == 0

    # Sent history
    sent_items = client.get("/sharing/sent", headers=_auth_header(doc_a["token"])).json()
    assert len(sent_items) == 1
    assert sent_items[0]["report_id"] == report_id
    assert sent_items[0]["status"] == "sent"

    # Third doctor and sender cannot decrypt
    deny_c = client.post(f"/sharing/{report_id}/decrypt", headers=_auth_header(doc_c["token"]))
    assert deny_c.status_code == 403
    deny_a = client.post(f"/sharing/{report_id}/decrypt", headers=_auth_header(doc_a["token"]))
    assert deny_a.status_code == 403

    # Recipient decrypts
    dec_resp = client.post(f"/sharing/{report_id}/decrypt", headers=_auth_header(doc_b["token"]))
    assert dec_resp.status_code == 200
    dec_data = dec_resp.json()
    assert dec_data["report"]["report_id"] == report_id
    assert dec_data["report"]["probabilities"]["MI"] == pytest.approx(0.81)
    assert dec_data["verification"]["recipient_authorized"] is True

    # Third doctor cannot acknowledge
    deny_ack = client.post(f"/sharing/{report_id}/acknowledge", headers=_auth_header(doc_c["token"]))
    assert deny_ack.status_code == 403

    # Recipient acknowledges -> sender sees updated status
    ack_resp = client.post(f"/sharing/{report_id}/acknowledge", headers=_auth_header(doc_b["token"]))
    assert ack_resp.status_code == 200
    assert ack_resp.json()["status"] == "acknowledged"

    sent_after = client.get("/sharing/sent", headers=_auth_header(doc_a["token"])).json()
    assert sent_after[0]["status"] == "acknowledged"
    assert sent_after[0]["acknowledged_at_utc"] is not None

    # Audit logs contain no plaintext medical data
    with get_connection(str(isolated_env)) as conn:
        audit_rows = conn.execute("SELECT event_type, detail FROM audit_events").fetchall()
    event_types = {r["event_type"] for r in audit_rows}
    assert {"REGISTER", "REPORT_SENT", "ACCESS_DENIED", "REPORT_DECRYPTED", "REPORT_ACKNOWLEDGED"}.issubset(event_types)
    for r in audit_rows:
        detail = r["detail"] or ""
        assert "probabilities" not in detail
        assert "heatmap" not in detail
        assert "0.81" not in detail


def test_tampered_ciphertext_and_aad_rejected_on_decrypt(isolated_env):
    doc_a = _register_doctor("t1@hosp.test", "Dr. T1")
    doc_b = _register_doctor("t2@hosp.test", "Dr. T2")
    report = _make_report()

    res = client.post(
        "/sharing/send",
        headers=_auth_header(doc_a["token"]),
        json={"recipient_doctor_id": doc_b["doctor"]["id"], "report": report},
    )
    report_id = res.json()["report_id"]

    # Tamper ciphertext in SQLite
    with get_connection(str(isolated_env)) as conn:
        row = conn.execute("SELECT ciphertext_b64, aad_b64 FROM encrypted_reports WHERE report_id = ?", (report_id,)).fetchone()
        raw_ct = bytearray(base64.b64decode(row["ciphertext_b64"]))
        raw_ct[0] ^= 0x01
        with conn:
            conn.execute(
                "UPDATE encrypted_reports SET ciphertext_b64 = ? WHERE report_id = ?",
                (base64.b64encode(raw_ct).decode("ascii"), report_id),
            )

    tamper_resp = client.post(f"/sharing/{report_id}/decrypt", headers=_auth_header(doc_b["token"]))
    assert tamper_resp.status_code == 400

    # Also test tampered AAD
    report2 = _make_report()
    res2 = client.post(
        "/sharing/send",
        headers=_auth_header(doc_a["token"]),
        json={"recipient_doctor_id": doc_b["doctor"]["id"], "report": report2},
    )
    rid2 = res2.json()["report_id"]
    with get_connection(str(isolated_env)) as conn:
        row2 = conn.execute("SELECT aad_b64 FROM encrypted_reports WHERE report_id = ?", (rid2,)).fetchone()
        aad_obj = json.loads(base64.b64decode(row2["aad_b64"]).decode("utf-8"))
        aad_obj["recipient_doctor_id"] = "tampered-id"
        bad_aad_b64 = base64.b64encode(json.dumps(aad_obj).encode("utf-8")).decode("ascii")
        with conn:
            conn.execute("UPDATE encrypted_reports SET aad_b64 = ? WHERE report_id = ?", (bad_aad_b64, rid2))

    aad_resp = client.post(f"/sharing/{rid2}/decrypt", headers=_auth_header(doc_b["token"]))
    assert aad_resp.status_code == 400


def test_duplicate_report_id_rejected_after_restart_and_concurrently():
    doc_a = _register_doctor("r1@hosp.test", "Dr. R1")
    doc_b = _register_doctor("r2@hosp.test", "Dr. R2")

    fixed_id = str(uuid.uuid4())
    report = _make_report(report_id=fixed_id)

    first = client.post(
        "/sharing/send",
        headers=_auth_header(doc_a["token"]),
        json={"recipient_doctor_id": doc_b["doctor"]["id"], "report": report},
    )
    assert first.status_code == 201

    # Simulate backend restart by clearing in-memory replay cache
    global_replay_cache.reset()
    after_restart = client.post(
        "/sharing/send",
        headers=_auth_header(doc_a["token"]),
        json={"recipient_doctor_id": doc_b["doctor"]["id"], "report": report},
    )
    assert after_restart.status_code == 400

    # Concurrent duplicate submissions
    concurrent_id = str(uuid.uuid4())
    concurrent_report = _make_report(report_id=concurrent_id)

    def _submit():
        return client.post(
            "/sharing/send",
            headers=_auth_header(doc_a["token"]),
            json={"recipient_doctor_id": doc_b["doctor"]["id"], "report": concurrent_report},
        ).status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        statuses = list(pool.map(lambda _: _submit(), range(4)))

    assert statuses.count(201) == 1
    assert statuses.count(400) == 3
