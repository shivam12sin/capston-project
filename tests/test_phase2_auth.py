"""
Phase 2 Tests: Argon2id Hashing, PBKDF2 Migration, HttpOnly Cookies,
CSRF Protection, Rate Limiting, CORS, and Authorization Isolation.
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from backend.app import app
from backend.database import get_connection, init_db
from backend.security.authentication import (
    hash_password_argon2,
    hash_password_pbkdf2,
    hash_token,
    verify_password_with_rehash,
)
from backend.security.rate_limit import auth_rate_limiter
from ml.security.encryption import generate_key_b64
from ml.security.replay_protection import global_replay_cache
from ml.security.report_schema import build_report


@pytest.fixture(autouse=True)
def isolated_phase2_env(tmp_path, monkeypatch):
    db_file = tmp_path / "phase2_auth.db"
    monkeypatch.setenv("SQLITE_DB_PATH", str(db_file))
    monkeypatch.setenv("AES_KEY_B64", generate_key_b64())
    monkeypatch.setenv("AUTH_RATE_LIMIT_MAX", "20")
    monkeypatch.setenv("AUTH_RATE_LIMIT_WINDOW_S", "60")
    auth_rate_limiter.reset()
    global_replay_cache.reset()
    init_db(str(db_file))
    yield db_file
    auth_rate_limiter.reset()
    global_replay_cache.reset()


def _register_payload(email: str, name: str = "Dr. Test", password: str = "CardioPass123"):
    return {
        "email": email,
        "full_name": name,
        "specialty": "Cardiology",
        "password": password,
        "confirm_password": password,
    }


def _make_report(record_id: str = "PTB-XL-VAL-08") -> dict:
    return build_report(
        report_id=str(uuid.uuid4()),
        record_id=record_id,
        probabilities={"NORM": 0.1, "MI": 0.85, "STTC": 0.02, "CD": 0.02, "HYP": 0.01},
        predictions={"NORM": False, "MI": True, "STTC": False, "CD": False, "HYP": False},
        model_name="Baseline 1D CNN",
        checkpoint_id="baseline_1dcnn_best.pt",
        calibrated=True,
        temperature=1.113,
        decision_threshold=0.5,
    ).model_dump()


def test_argon2id_hashing_and_malformed_hash_handling():
    h1 = hash_password_argon2("SecureCardio99")
    h2 = hash_password_argon2("SecureCardio99")
    assert h1.startswith("$argon2id$")
    assert h1 != h2

    ok, rehash = verify_password_with_rehash("SecureCardio99", h1)
    assert ok is True
    assert rehash is False

    bad, _ = verify_password_with_rehash("WrongPassword", h1)
    assert bad is False

    malformed, _ = verify_password_with_rehash("anything", "not-a-valid-hash")
    assert malformed is False


def test_legacy_pbkdf2_verifies_and_upgrades_to_argon2id_on_login(isolated_phase2_env):
    legacy_hash = hash_password_pbkdf2("LegacyPass2026")
    doc_id = str(uuid.uuid4())
    now_utc = datetime.now(timezone.utc).isoformat()
    with get_connection(str(isolated_phase2_env)) as conn:
        with conn:
            conn.execute(
                "INSERT INTO doctors (id, email, full_name, specialty, password_hash, created_at_utc) VALUES (?, ?, ?, ?, ?, ?)",
                (doc_id, "legacy@clinic.test", "Dr. Legacy", "Internal Medicine", legacy_hash, now_utc),
            )

    client = TestClient(app)
    resp = client.post("/auth/login", json={"email": "legacy@clinic.test", "password": "LegacyPass2026"})
    assert resp.status_code == 200

    with get_connection(str(isolated_phase2_env)) as conn:
        row = conn.execute("SELECT password_hash FROM doctors WHERE id = ?", (doc_id,)).fetchone()
        assert row["password_hash"].startswith("$argon2id$")
        assert row["password_hash"] != legacy_hash


def test_registration_validation_and_no_plaintext_passwords(isolated_phase2_env):
    client = TestClient(app)

    # Mismatched confirm_password rejected
    mismatch = client.post(
        "/auth/register",
        json={
            "email": "a@clinic.test",
            "full_name": "Dr. A",
            "password": "Password123",
            "confirm_password": "Password999",
        },
    )
    assert mismatch.status_code == 400

    # Weak password rejected
    weak = client.post(
        "/auth/register",
        json={
            "email": "a@clinic.test",
            "full_name": "Dr. A",
            "password": "onlyletters",
            "confirm_password": "onlyletters",
        },
    )
    assert weak.status_code == 400

    # Valid registration stores Argon2id hash, never plaintext
    ok = client.post("/auth/register", json=_register_payload("a@clinic.test", "Dr. A", "StrongPass123"))
    assert ok.status_code == 201
    data = ok.json()
    assert "password_hash" not in data["doctor"]
    assert data["doctor"]["email_verified"] is False

    with get_connection(str(isolated_phase2_env)) as conn:
        row = conn.execute("SELECT password_hash FROM doctors WHERE email = 'a@clinic.test'").fetchone()
        assert row["password_hash"].startswith("$argon2id$")
        assert "StrongPass123" not in row["password_hash"]


def test_login_generic_error_and_session_rotation(isolated_phase2_env):
    client = TestClient(app)
    client.post("/auth/register", json=_register_payload("rot@clinic.test", "Dr. Rot", "RotatePass123"))

    # Generic invalid credentials for both unknown email and wrong password
    r1 = client.post("/auth/login", json={"email": "nobody@clinic.test", "password": "RotatePass123"})
    r2 = client.post("/auth/login", json={"email": "rot@clinic.test", "password": "WrongPass123"})
    assert r1.status_code == 401 and r2.status_code == 401
    assert r1.json()["detail"] == r2.json()["detail"]

    # First login cookie
    l1 = client.post("/auth/login", json={"email": "rot@clinic.test", "password": "RotatePass123"})
    assert l1.status_code == 200
    cookie1 = l1.cookies.get("ecg_session")
    assert cookie1

    # Second login rotates session -> prior cookie1 must be revoked
    l2 = client.post("/auth/login", json={"email": "rot@clinic.test", "password": "RotatePass123"})
    assert l2.status_code == 200
    cookie2 = l2.cookies.get("ecg_session")
    assert cookie2 and cookie2 != cookie1

    with get_connection(str(isolated_phase2_env)) as conn:
        old_row = conn.execute("SELECT revoked FROM sessions WHERE token_hash = ?", (hash_token(cookie1),)).fetchone()
        new_row = conn.execute("SELECT revoked FROM sessions WHERE token_hash = ?", (hash_token(cookie2),)).fetchone()
        assert old_row["revoked"] == 1
        assert new_row["revoked"] == 0


def test_httponly_cookie_csrf_protection_and_logout(isolated_phase2_env):
    client = TestClient(app)
    reg = client.post("/auth/register", json=_register_payload("csrf@clinic.test", "Dr. Csrf", "CsrfPass123"))
    assert reg.status_code == 201
    set_cookie_headers = reg.headers.get_list("set-cookie")
    session_header = [h for h in set_cookie_headers if h.startswith("ecg_session=")][0]
    assert "HttpOnly" in session_header
    assert "SameSite=lax" in session_header

    csrf_cookie = client.cookies.get("ecg_csrf")
    assert csrf_cookie

    # Missing CSRF token on state-changing PATCH /auth/me -> 403
    no_csrf = client.patch("/auth/me", json={"full_name": "Dr. Changed"})
    assert no_csrf.status_code == 403

    # Invalid CSRF token -> 403
    bad_csrf = client.patch(
        "/auth/me",
        json={"full_name": "Dr. Changed"},
        headers={"X-CSRF-Token": "invalid-csrf-token"},
    )
    assert bad_csrf.status_code == 403

    # Valid CSRF token -> 200
    ok_csrf = client.patch(
        "/auth/me",
        json={"full_name": "Dr. Updated", "specialty": "Electrophysiology"},
        headers={"X-CSRF-Token": csrf_cookie},
    )
    assert ok_csrf.status_code == 200
    assert ok_csrf.json()["full_name"] == "Dr. Updated"
    assert ok_csrf.json()["specialty"] == "Electrophysiology"

    # Logout with valid CSRF revokes session and expires cookie
    logout_resp = client.post("/auth/logout", headers={"X-CSRF-Token": csrf_cookie})
    assert logout_resp.status_code == 200
    assert client.get("/auth/me").status_code == 401


def test_rate_limiting_returns_429(monkeypatch):
    monkeypatch.setenv("AUTH_RATE_LIMIT_MAX", "3")
    monkeypatch.setenv("AUTH_RATE_LIMIT_WINDOW_S", "60")
    auth_rate_limiter.reset()

    client = TestClient(app)
    for _ in range(3):
        r = client.post("/auth/login", json={"email": "rate@clinic.test", "password": "BadPassword1"})
        assert r.status_code == 401

    blocked = client.post("/auth/login", json={"email": "rate@clinic.test", "password": "BadPassword1"})
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers


def test_cors_approved_vs_unapproved_origins():
    client = TestClient(app)
    ok = client.options(
        "/auth/me",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert ok.headers.get("access-control-allow-credentials") == "true"

    bad = client.options(
        "/auth/me",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert bad.headers.get("access-control-allow-origin") is None


def test_two_independent_cookie_sessions_and_no_identity_spoofing():
    client_a = TestClient(app)
    client_b = TestClient(app)

    reg_a = client_a.post("/auth/register", json=_register_payload("doca@clinic.test", "Dr. A", "PassWordA1"))
    reg_b = client_b.post("/auth/register", json=_register_payload("docb@clinic.test", "Dr. B", "PassWordB1"))
    assert reg_a.status_code == 201 and reg_b.status_code == 201

    csrf_a = client_a.cookies.get("ecg_csrf")
    csrf_b = client_b.cookies.get("ecg_csrf")
    doc_b_id = reg_b.json()["doctor"]["id"]
    doc_a_id = reg_a.json()["doctor"]["id"]

    # Send report as Doctor A to Doctor B via HttpOnly cookie + CSRF
    report = _make_report()
    send_resp = client_a.post(
        "/sharing/send",
        headers={"X-CSRF-Token": csrf_a},
        json={"recipient_doctor_id": doc_b_id, "report": report, "sender_doctor_id": doc_b_id},
    )
    assert send_resp.status_code == 201
    # Sender identity is always derived from authenticated session, never spoofable
    assert send_resp.json()["sender_doctor_id"] == doc_a_id

    report_id = send_resp.json()["report_id"]

    # Doctor A cannot decrypt Doctor B's report (403)
    assert client_a.post(f"/sharing/{report_id}/decrypt", headers={"X-CSRF-Token": csrf_a}).status_code == 403

    # Doctor B can decrypt and acknowledge
    dec_b = client_b.post(f"/sharing/{report_id}/decrypt", headers={"X-CSRF-Token": csrf_b})
    assert dec_b.status_code == 200
    assert dec_b.json()["report"]["report_id"] == report_id


def test_csrf_rejects_injected_cookie_cross_session_expired_and_bad_origin():
    import hashlib
    import hmac as _hmac
    from backend.security.authentication import _get_csrf_secret_bytes

    client_a = TestClient(app)
    client_b = TestClient(app)

    client_a.post("/auth/register", json=_register_payload("ca@clinic.test", "Dr. CA", "PassWordA1"))
    client_b.post("/auth/register", json=_register_payload("cb@clinic.test", "Dr. CB", "PassWordB1"))

    csrf_a = client_a.cookies.get("ecg_csrf")
    csrf_b = client_b.cookies.get("ecg_csrf")

    # 1. Cookie-tossing / injected unsigned double-submit token -> 403
    client_a.cookies.set("ecg_csrf", "attacker-injected-token")
    injected = client_a.patch(
        "/auth/me",
        json={"full_name": "Hacked"},
        headers={"X-CSRF-Token": "attacker-injected-token"},
    )
    assert injected.status_code == 403

    # 2. Cross-session CSRF reuse (Doctor B's signed token sent with Doctor A's session) -> 403
    client_a.cookies.set("ecg_csrf", csrf_b)
    cross = client_a.patch(
        "/auth/me",
        json={"full_name": "Cross"},
        headers={"X-CSRF-Token": csrf_b},
    )
    assert cross.status_code == 403

    # 3. Expired signed CSRF token -> 403
    binding = csrf_a.split(".")[0]
    old_ts = str(1000000)
    payload = f"{binding}.{old_ts}.deadbeef1234"
    sig = _hmac.new(_get_csrf_secret_bytes(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    expired_csrf = f"{payload}.{sig}"
    client_a.cookies.set("ecg_csrf", expired_csrf)
    exp_resp = client_a.patch(
        "/auth/me",
        json={"full_name": "Expired"},
        headers={"X-CSRF-Token": expired_csrf},
    )
    assert exp_resp.status_code == 403

    # 4. Bad Origin header on state-changing request -> 403
    client_a.cookies.set("ecg_csrf", csrf_a)
    bad_origin = client_a.patch(
        "/auth/me",
        json={"full_name": "BadOrigin"},
        headers={"X-CSRF-Token": csrf_a, "Origin": "https://attacker.example"},
    )
    assert bad_origin.status_code == 403

    # 5. Valid session-bound CSRF + approved Origin -> 200
    ok_resp = client_a.patch(
        "/auth/me",
        json={"full_name": "Dr. Valid"},
        headers={"X-CSRF-Token": csrf_a, "Origin": "http://localhost:5173"},
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json()["full_name"] == "Dr. Valid"


def test_spoofed_forwarded_for_cannot_bypass_rate_limit(monkeypatch):
    monkeypatch.setenv("AUTH_RATE_LIMIT_MAX", "2")
    monkeypatch.setenv("AUTH_RATE_LIMIT_WINDOW_S", "60")
    auth_rate_limiter.reset()

    client = TestClient(app)
    for i in range(2):
        r = client.post(
            "/auth/login",
            json={"email": "spoof@clinic.test", "password": "BadPassword1"},
            headers={"X-Forwarded-For": f"10.0.0.{i + 1}"},
        )
        assert r.status_code == 401

    blocked = client.post(
        "/auth/login",
        json={"email": "spoof@clinic.test", "password": "BadPassword1"},
        headers={"X-Forwarded-For": "10.0.0.99"},
    )
    assert blocked.status_code == 429
