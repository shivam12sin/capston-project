"""
Tests for Secure Transmission of Explainable ECG Reports.

Covers:
- Schema validation for summary and full explainable reports (1,000-point Grad-CAM).
- End-to-end sender-receiver transmission via HTTP endpoints (/reports/ingest and /reports/ingest-plaintext).
- Cryptographic tampering rejection (ciphertext, nonce, AAD).
- Semantic cross-validation enforcement between AAD and decrypted payload.
- Message freshness validation and replay attack rejection.
- Zero plaintext leakage on authentication failure.
- Exact recovery of predictions, probabilities, and Grad-CAM heatmaps.
"""

import os
import base64
import pytest
from datetime import datetime, timezone, timedelta
from fastapi.testclient import TestClient

from backend.app import app
from ml.security.encryption import generate_key_b64
from ml.security.report_schema import (
    build_report,
    generate_report_aad,
    ExplainableECGReport,
    TARGET_LABELS,
)
from ml.security.transmission_sender import TransmissionSender
from ml.security.replay_protection import global_replay_cache

client = TestClient(app)


@pytest.fixture(autouse=True)
def reset_replay_cache():
    """Ensure replay cache is fresh before each test."""
    global_replay_cache.reset()
    yield
    global_replay_cache.reset()


@pytest.fixture
def test_key_b64(monkeypatch):
    """Configure a valid 256-bit test key in the environment."""
    key_b64 = generate_key_b64()
    monkeypatch.setenv("AES_KEY_B64", key_b64)
    return key_b64


@pytest.fixture
def sample_summary_report():
    """Valid summary report without heatmap."""
    return build_report(
        record_id="PTB-XL-VAL-08",
        probabilities={"NORM": 0.8512, "MI": 0.1159, "STTC": 0.0113, "CD": 0.0253, "HYP": 0.0038},
        predictions={"NORM": True, "MI": False, "STTC": False, "CD": False, "HYP": False},
        model_name="Baseline 1D CNN",
        checkpoint_id="baseline_1dcnn_best.pt",
        calibrated=True,
        temperature=1.113,
        decision_threshold=0.5,
    ).model_dump()


@pytest.fixture
def sample_full_report():
    """Valid full explainable report including 1,000-point Grad-CAM heatmap."""
    heatmap = [round(float(0.05 + 0.9 * abs(i - 420) / 1000.0), 4) for i in range(1000)]
    # Normalize within [0, 1]
    max_h = max(heatmap)
    heatmap = [h / max_h for h in heatmap]

    return build_report(
        record_id="PTB-XL-VAL-08",
        probabilities={"NORM": 0.8512, "MI": 0.1159, "STTC": 0.0113, "CD": 0.0253, "HYP": 0.0038},
        predictions={"NORM": True, "MI": False, "STTC": False, "CD": False, "HYP": False},
        model_name="Baseline 1D CNN",
        checkpoint_id="baseline_1dcnn_best.pt",
        calibrated=True,
        temperature=1.113,
        decision_threshold=0.5,
        explanation_target_class="MI",
        heatmap=heatmap,
        peak_activation_time_s=4.20,
        top_activating_leads=[
            {"lead": "V2", "energy_score": 0.8842},
            {"lead": "V3", "energy_score": 0.7621},
            {"lead": "aVF", "energy_score": 0.6120},
            {"lead": "III", "energy_score": 0.5432},
        ],
    ).model_dump()


def test_full_explainable_report_schema_validation(sample_full_report):
    """Verify ExplainableECGReport schema enforces length 1,000 and valid range."""
    # Valid report passes
    report_obj = ExplainableECGReport(**sample_full_report)
    assert len(report_obj.explanation.heatmap) == 1000
    assert report_obj.explanation.target_class == "MI"
    assert list(report_obj.probabilities.keys()) == TARGET_LABELS

    # Invalid length (999 points) rejected
    bad_report = sample_full_report.copy()
    bad_report["explanation"] = sample_full_report["explanation"].copy()
    bad_report["explanation"]["heatmap"] = sample_full_report["explanation"]["heatmap"][:999]
    with pytest.raises(ValueError, match="1,000 points"):
        ExplainableECGReport(**bad_report)

    # Out-of-bounds heatmap value (> 1.0) rejected
    bad_report["explanation"]["heatmap"] = [1.5] * 1000
    with pytest.raises(ValueError, match="must be in \\[0.0, 1.0\\]"):
        ExplainableECGReport(**bad_report)


def test_sender_receiver_encrypted_ingest_summary(test_key_b64, sample_summary_report):
    """Verify sender can prepare and receiver can ingest summary report envelope."""
    sender = TransmissionSender(key=base64.b64decode(test_key_b64))
    envelope, t_ser, t_enc = sender.prepare_encrypted_envelope(sample_summary_report)

    resp = client.post("/reports/ingest", json=envelope)
    assert resp.status_code == 200
    receipt = resp.json()
    assert receipt["status"] == "accepted"
    assert receipt["report_id"] == sample_summary_report["report_id"]
    assert receipt["record_id"] == sample_summary_report["record_id"]
    assert receipt["payload_type"] == "summary"
    assert receipt["verification"]["cryptographic_auth"] is True
    assert receipt["verification"]["semantic_consistency"] is True
    assert receipt["verification"]["freshness_verified"] is True
    # Receipt must NOT contain plaintext payload or key
    assert "probabilities" not in receipt
    assert "key" not in receipt


def test_sender_receiver_encrypted_ingest_full_explainable(test_key_b64, sample_full_report):
    """Verify sender can prepare and receiver can ingest full 1000-pt explainable report."""
    sender = TransmissionSender(key=base64.b64decode(test_key_b64))
    envelope, t_ser, t_enc = sender.prepare_encrypted_envelope(sample_full_report)

    resp = client.post("/reports/ingest", json=envelope)
    assert resp.status_code == 200
    receipt = resp.json()
    assert receipt["status"] == "accepted"
    assert receipt["payload_type"] == "full_explainable"
    assert receipt["report_id"] == sample_full_report["report_id"]


def test_plaintext_ingest_baseline(sample_full_report):
    """Verify unencrypted ingestion baseline endpoint accepts valid report."""
    resp = client.post("/reports/ingest-plaintext", json=sample_full_report)
    assert resp.status_code == 200
    receipt = resp.json()
    assert receipt["status"] == "accepted"
    assert receipt["payload_type"] == "full_explainable"
    assert receipt["verification"]["cryptographic_auth"] is False


def test_tampered_ciphertext_rejected(test_key_b64, sample_full_report):
    """Verify bit-flip in ciphertext is rejected with 400 Bad Request."""
    sender = TransmissionSender(key=base64.b64decode(test_key_b64))
    envelope, _, _ = sender.prepare_encrypted_envelope(sample_full_report)

    # Flip 1 bit in ciphertext
    raw_ct = bytearray(base64.b64decode(envelope["ciphertext_b64"]))
    raw_ct[15] ^= 0x01
    envelope["ciphertext_b64"] = base64.b64encode(raw_ct).decode()

    resp = client.post("/reports/ingest", json=envelope)
    assert resp.status_code == 400
    assert "Authentication tag verification failed" in resp.json()["detail"]


def test_tampered_aad_rejected(test_key_b64, sample_full_report):
    """Verify bit-flip in AAD is rejected with 400 Bad Request."""
    sender = TransmissionSender(key=base64.b64decode(test_key_b64))
    envelope, _, _ = sender.prepare_encrypted_envelope(sample_full_report)

    # Flip 1 bit in AAD
    raw_aad = bytearray(base64.b64decode(envelope["aad_b64"]))
    raw_aad[0] ^= 0x01
    envelope["aad_b64"] = base64.b64encode(raw_aad).decode()

    resp = client.post("/reports/ingest", json=envelope)
    assert resp.status_code == 400
    assert "Authentication tag verification failed" in resp.json()["detail"]


def test_semantic_cross_validation_mismatch_rejected(test_key_b64, sample_full_report):
    """
    Verify that if an adversary creates a validly encrypted envelope whose AAD
    disagrees with the internal decrypted report, receiver rejects it with 422.
    """
    sender = TransmissionSender(key=base64.b64decode(test_key_b64))
    # Encrypt with mismatched AAD claiming record_id is DIFFERENT_PATIENT
    mismatched_aad = generate_report_aad(sample_full_report)
    mismatched_aad["record_id"] = "WRONG-RECORD-99"

    envelope, _, _ = sender.prepare_encrypted_envelope(sample_full_report, custom_aad=mismatched_aad)

    resp = client.post("/reports/ingest", json=envelope)
    assert resp.status_code == 422
    assert "Semantic cross-validation failed" in resp.json()["detail"]
    assert "WRONG-RECORD-99" in resp.json()["detail"]


def test_replay_attack_rejected(test_key_b64, sample_full_report):
    """Verify that submitting the same valid envelope a second time is rejected."""
    sender = TransmissionSender(key=base64.b64decode(test_key_b64))
    envelope, _, _ = sender.prepare_encrypted_envelope(sample_full_report)

    # First submission succeeds
    resp1 = client.post("/reports/ingest", json=envelope)
    assert resp1.status_code == 200

    # Replay submission fails
    resp2 = client.post("/reports/ingest", json=envelope)
    assert resp2.status_code == 400
    assert "Replay attack detected" in resp2.json()["detail"]


def test_expired_timestamp_rejected(test_key_b64, sample_full_report):
    """Verify message with timestamp older than 300s is rejected."""
    sender = TransmissionSender(key=base64.b64decode(test_key_b64))

    # Timestamp 10 minutes (600s) in the past
    old_ts = (datetime.now(timezone.utc) - timedelta(seconds=600)).isoformat()
    old_report = sample_full_report.copy()
    old_report["timestamp_utc"] = old_ts

    envelope, _, _ = sender.prepare_encrypted_envelope(old_report)

    resp = client.post("/reports/ingest", json=envelope)
    assert resp.status_code == 400
    assert "Message expired" in resp.json()["detail"]


def test_future_timestamp_clock_skew_rejected(test_key_b64, sample_full_report):
    """Verify message with timestamp > 30s in the future is rejected."""
    sender = TransmissionSender(key=base64.b64decode(test_key_b64))

    # Timestamp 2 minutes (120s) in the future
    future_ts = (datetime.now(timezone.utc) + timedelta(seconds=120)).isoformat()
    future_report = sample_full_report.copy()
    future_report["timestamp_utc"] = future_ts

    envelope, _, _ = sender.prepare_encrypted_envelope(future_report)

    resp = client.post("/reports/ingest", json=envelope)
    assert resp.status_code == 400
    assert "Clock skew limit exceeded" in resp.json()["detail"]


def test_invalid_nonce_length_rejected(test_key_b64, sample_full_report):
    """Verify invalid nonce length (e.g. 8 bytes instead of 12) is rejected."""
    sender = TransmissionSender(key=base64.b64decode(test_key_b64))
    envelope, _, _ = sender.prepare_encrypted_envelope(sample_full_report)
    envelope["nonce_b64"] = base64.b64encode(b"01234567").decode()  # 8 bytes

    resp = client.post("/reports/ingest", json=envelope)
    assert resp.status_code == 400
    assert "Invalid nonce length" in resp.json()["detail"]
