"""
Milestone 5 End-to-End Integration Test Suite.
Verifies the complete pipeline flow:
Health -> Metadata -> Demo Records -> Inference -> Grad-CAM -> AES-GCM Encrypt -> Tamper Reject -> Decrypt.
"""

import base64
import pytest
from fastapi.testclient import TestClient

from backend.app import app
from ml.security.encryption import generate_key_b64

client = TestClient(app)


def test_full_pipeline_end_to_end(monkeypatch):
    # 1. Health check
    health_resp = client.get("/health")
    assert health_resp.status_code == 200
    health = health_resp.json()
    assert health["status"] == "ok"
    assert health["model_loaded"] is True
    assert "Baseline" in health["model_name"]

    # 2. Metadata check
    meta_resp = client.get("/metadata")
    assert meta_resp.status_code == 200
    meta = meta_resp.json()
    assert meta["target_labels"] == ["NORM", "MI", "STTC", "CD", "HYP"]
    assert meta["sampling_rate_hz"] == 100
    assert meta["signal_length_samples"] == 1000
    assert meta["temperature"] == 1.113

    # 3. Retrieve demo validation records
    records_resp = client.get("/records/demo")
    assert records_resp.status_code == 200
    records = records_resp.json()
    assert len(records) >= 3

    # Select deterministic validation record: PTB-XL-VAL-08 (Record 8 from Fold 9)
    target_record = next((r for r in records if r["record_id"] == "PTB-XL-VAL-08"), records[0])
    rec_id = target_record["record_id"]

    # 4. Request prediction for the record
    pred_resp = client.post(
        "/predict",
        json={"record_id": rec_id, "apply_calibration": True},
    )
    assert pred_resp.status_code == 200
    prediction = pred_resp.json()
    assert prediction["record_id"] == rec_id

    # Verify all 5 classes present with valid probabilities in [0, 1]
    for cls in ["NORM", "MI", "STTC", "CD", "HYP"]:
        assert cls in prediction["raw_probabilities"]
        assert cls in prediction["calibrated_probabilities"]
        assert cls in prediction["predictions"]
        assert 0.0 <= prediction["raw_probabilities"][cls] <= 1.0
        assert 0.0 <= prediction["calibrated_probabilities"][cls] <= 1.0
        assert isinstance(prediction["predictions"][cls], bool)

    # 5. Request matching Grad-CAM explanation for target class MI
    explain_resp = client.post(
        "/explain",
        json={"record_id": rec_id, "target_class": "MI"},
    )
    assert explain_resp.status_code == 200
    explanation = explain_resp.json()
    assert explanation["record_id"] == rec_id
    assert explanation["target_class"] == "MI"
    assert len(explanation["heatmap"]) == 1000
    assert min(explanation["heatmap"]) >= 0.0
    assert max(explanation["heatmap"]) <= 1.0
    assert "peak_activation_time_s" in explanation
    assert "top_lead_summary" in explanation

    # 6. Create and encrypt structured diagnostic report using server-side key
    key_b64 = generate_key_b64()
    monkeypatch.setenv("AES_KEY_B64", key_b64)

    report_dict = {
        "schema_version": "1.0.0",
        "record_id": rec_id,
        "probabilities": prediction["calibrated_probabilities"],
        "predictions": prediction["predictions"],
        "model_name": prediction["model_name"],
        "gradcam_peak_time_s": explanation["peak_activation_time_s"],
        "disclaimer": "Educational research prototype only.",
    }
    aad_dict = {"schema": "1.0.0", "record_id": rec_id}

    enc_resp = client.post(
        "/reports/encrypt",
        json={"report": report_dict, "aad": aad_dict},
    )
    assert enc_resp.status_code == 200
    envelope = enc_resp.json()
    assert "nonce_b64" in envelope
    assert "ciphertext_b64" in envelope
    assert len(base64.b64decode(envelope["nonce_b64"])) == 12  # 96-bit nonce

    # 7. Authorized decryption recovers report using server key
    dec_resp = client.post(
        "/reports/decrypt",
        json={
            "nonce_b64": envelope["nonce_b64"],
            "ciphertext_b64": envelope["ciphertext_b64"],
            "aad_b64": envelope["aad_b64"],
        },
    )
    assert dec_resp.status_code == 200
    decrypted = dec_resp.json()["report"]
    assert decrypted["record_id"] == rec_id
    assert decrypted["predictions"] == report_dict["predictions"]
    assert decrypted["probabilities"] == report_dict["probabilities"]

    # 8. Adversarial tampering test 1: flip 1 bit in ciphertext
    raw_ct = bytearray(base64.b64decode(envelope["ciphertext_b64"]))
    raw_ct[8] ^= 0x01  # Flip single bit
    tampered_ct = base64.b64encode(raw_ct).decode("utf-8")

    tamper_ct_resp = client.post(
        "/reports/decrypt",
        json={
            "nonce_b64": envelope["nonce_b64"],
            "ciphertext_b64": tampered_ct,
            "aad_b64": envelope["aad_b64"],
        },
    )
    assert tamper_ct_resp.status_code == 400
    assert "Authentication tag verification failed" in tamper_ct_resp.json()["detail"]

    # 9. Adversarial tampering test 2: modify authenticated additional data (AAD)
    raw_aad = bytearray(base64.b64decode(envelope["aad_b64"]))
    raw_aad[0] ^= 0x01  # Alter AAD byte
    tampered_aad = base64.b64encode(raw_aad).decode("utf-8")

    tamper_aad_resp = client.post(
        "/reports/decrypt",
        json={
            "nonce_b64": envelope["nonce_b64"],
            "ciphertext_b64": envelope["ciphertext_b64"],
            "aad_b64": tampered_aad,
        },
    )
    assert tamper_aad_resp.status_code == 400
    assert "Authentication tag verification failed" in tamper_aad_resp.json()["detail"]
