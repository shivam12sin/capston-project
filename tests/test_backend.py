"""
Integration tests for FastAPI backend endpoints (backend.app).
"""

import base64
import pytest
from fastapi.testclient import TestClient

from backend.app import app
from ml.security.encryption import generate_key_b64

client = TestClient(app)


def test_health_endpoint():
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["model_loaded"] is True
    assert "Baseline" in data["model_name"]


def test_metadata_endpoint():
    response = client.get("/metadata")
    assert response.status_code == 200
    data = response.json()
    assert data["target_labels"] == ["NORM", "MI", "STTC", "CD", "HYP"]
    assert len(data["lead_names"]) == 12
    assert data["sampling_rate_hz"] == 100
    assert data["signal_length_samples"] == 1000
    assert data["temperature"] == 1.113
    assert data["decision_threshold"] == 0.5


def test_demo_records_endpoint():
    response = client.get("/records/demo")
    assert response.status_code == 200
    records = response.json()
    assert len(records) >= 3
    rec = records[0]
    assert "record_id" in rec
    assert len(rec["waveform"]) == 12
    assert len(rec["waveform"][0]) == 1000


def test_predict_endpoint_valid_signal():
    # Grab first demo record waveform
    demo_resp = client.get("/records/demo")
    waveform = demo_resp.json()[0]["waveform"]

    response = client.post(
        "/predict",
        json={"signal": waveform, "record_id": "TEST-REC-01", "apply_calibration": True},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["record_id"] == "TEST-REC-01"
    assert set(data["raw_probabilities"].keys()) == {"NORM", "MI", "STTC", "CD", "HYP"}
    assert set(data["calibrated_probabilities"].keys()) == {"NORM", "MI", "STTC", "CD", "HYP"}
    assert set(data["predictions"].keys()) == {"NORM", "MI", "STTC", "CD", "HYP"}
    assert data["latency_ms"] > 0


def test_predict_endpoint_invalid_shape_rejected():
    invalid_signal = [[0.0] * 500 for _ in range(5)]
    response = client.post("/predict", json={"signal": invalid_signal})
    assert response.status_code == 400
    assert "Invalid signal shape" in response.json()["detail"]


def test_explain_endpoint_valid():
    demo_resp = client.get("/records/demo")
    waveform = demo_resp.json()[0]["waveform"]

    response = client.post(
        "/explain",
        json={"signal": waveform, "target_class": "MI", "record_id": "TEST-REC-01"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["target_class"] == "MI"
    assert len(data["heatmap"]) == 1000
    assert min(data["heatmap"]) >= 0.0
    assert max(data["heatmap"]) <= 1.0
    assert "peak_activation_time_s" in data
    assert "top_lead_summary" in data


def test_explain_endpoint_invalid_class_rejected():
    demo_resp = client.get("/records/demo")
    waveform = demo_resp.json()[0]["waveform"]

    response = client.post(
        "/explain",
        json={"signal": waveform, "target_class": "INVALID_CLASS"},
    )
    assert response.status_code == 400
    assert "Unknown target class" in response.json()["detail"]


def test_encrypt_and_decrypt_endpoints_roundtrip(monkeypatch):
    key_b64 = generate_key_b64()
    monkeypatch.setenv("AES_KEY_B64", key_b64)

    test_report = {
        "record_id": "VAL-ECG-008",
        "predictions": {"NORM": False, "MI": True, "STTC": False, "CD": False, "HYP": False},
        "probabilities": {"NORM": 0.04, "MI": 0.89, "STTC": 0.11, "CD": 0.03, "HYP": 0.01},
        "notes": "Validation sample report test",
    }
    aad = {"schema": "1.0.0", "origin": "ECG-Capstone-Backend"}

    # Encrypt (no key in body)
    enc_resp = client.post(
        "/reports/encrypt",
        json={"report": test_report, "aad": aad},
    )
    assert enc_resp.status_code == 200
    envelope = enc_resp.json()
    assert "nonce_b64" in envelope
    assert "ciphertext_b64" in envelope

    # Decrypt (no key in body)
    dec_resp = client.post(
        "/reports/decrypt",
        json={
            "nonce_b64": envelope["nonce_b64"],
            "ciphertext_b64": envelope["ciphertext_b64"],
            "aad_b64": envelope["aad_b64"],
        },
    )
    assert dec_resp.status_code == 200
    dec_data = dec_resp.json()["report"]
    assert dec_data["record_id"] == test_report["record_id"]
    assert dec_data["predictions"] == test_report["predictions"]


def test_decrypt_endpoint_ciphertext_tampering_rejected(monkeypatch):
    key_b64 = generate_key_b64()
    monkeypatch.setenv("AES_KEY_B64", key_b64)

    test_report = {"record_id": "TEST", "result": "clean"}

    enc_resp = client.post(
        "/reports/encrypt",
        json={"report": test_report},
    )
    envelope = enc_resp.json()

    # Tamper with ciphertext
    raw_ct = bytearray(base64.b64decode(envelope["ciphertext_b64"]))
    raw_ct[4] ^= 0xFF
    tampered_ct = base64.b64encode(raw_ct).decode("utf-8")

    dec_resp = client.post(
        "/reports/decrypt",
        json={
            "nonce_b64": envelope["nonce_b64"],
            "ciphertext_b64": tampered_ct,
        },
    )
    assert dec_resp.status_code == 400
    assert "Authentication tag verification failed" in dec_resp.json()["detail"]


def test_decrypt_endpoint_aad_tampering_rejected(monkeypatch):
    key_b64 = generate_key_b64()
    monkeypatch.setenv("AES_KEY_B64", key_b64)

    test_report = {"record_id": "TEST", "result": "clean"}
    aad = {"schema": "1.0.0", "origin": "ECG-Backend"}

    enc_resp = client.post(
        "/reports/encrypt",
        json={"report": test_report, "aad": aad},
    )
    envelope = enc_resp.json()

    # Tamper with AAD
    raw_aad = bytearray(base64.b64decode(envelope["aad_b64"]))
    raw_aad[0] ^= 0x01
    tampered_aad = base64.b64encode(raw_aad).decode("utf-8")

    dec_resp = client.post(
        "/reports/decrypt",
        json={
            "nonce_b64": envelope["nonce_b64"],
            "ciphertext_b64": envelope["ciphertext_b64"],
            "aad_b64": tampered_aad,
        },
    )
    assert dec_resp.status_code == 400
    assert "Authentication tag verification failed" in dec_resp.json()["detail"]


def test_encryption_fails_when_server_key_missing(monkeypatch):
    monkeypatch.delenv("AES_KEY_B64", raising=False)
    test_report = {"record_id": "TEST", "result": "clean"}

    enc_resp = client.post("/reports/encrypt", json={"report": test_report})
    assert enc_resp.status_code == 500
    assert "Server encryption key" in enc_resp.json()["detail"]


def test_predict_by_record_id_without_signal():
    response = client.post(
        "/predict",
        json={"record_id": "PTB-XL-VAL-08", "apply_calibration": True},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["record_id"] == "PTB-XL-VAL-08"
    assert len(data["calibrated_probabilities"]) == 5
    assert all(0.0 <= p <= 1.0 for p in data["calibrated_probabilities"].values())
    assert set(data["predictions"].keys()) == {"NORM", "MI", "STTC", "CD", "HYP"}


def test_explain_by_record_id_without_signal():
    response = client.post(
        "/explain",
        json={"record_id": "PTB-XL-VAL-08", "target_class": "MI"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["record_id"] == "PTB-XL-VAL-08"
    assert data["target_class"] == "MI"
    assert len(data["heatmap"]) == 1000


def test_predict_missing_signal_and_record_id_rejected():
    response = client.post("/predict", json={})
    assert response.status_code == 400
    assert "Either 'signal'" in response.json()["detail"]


def test_predict_unsupported_record_id_rejected():
    response = client.post("/predict", json={"record_id": "NON_EXISTENT_9999"})
    assert response.status_code == 400
    assert "not found in supported records" in response.json()["detail"]


def test_model_service_rejects_nans():
    from backend.app import model_service
    import numpy as np

    nan_signal = np.full((12, 1000), np.nan).tolist()
    with pytest.raises(ValueError, match="NaN or Infinite"):
        model_service.validate_and_preprocess_signal(nan_signal)


def test_training_inference_preprocessing_parity():
    """
    Verify exact mathematical parity between training pipeline preprocessing
    and ModelService.validate_and_preprocess_signal across leads, shape, and numerical handling.
    """
    import os
    import wfdb
    import numpy as np
    from backend.app import model_service
    from ml.data_pipeline.dataset import preprocess_signal

    rec_path = "data/raw/ptb-xl/records100/00000/00008_lr"
    if not os.path.exists(rec_path + ".hea"):
        pytest.skip("PTB-XL record 8 waveform file not found")

    rec = wfdb.rdrecord(rec_path)
    raw_sig = rec.p_signal  # (1000, 12) in mV

    # Training preprocessing
    train_sig_norm = preprocess_signal(raw_sig, norm_method="dataset")  # (12, 1000)

    # Inference preprocessing (testing both (12, 1000) and (1000, 12) orientations)
    inf_tensor_1 = model_service.validate_and_preprocess_signal(raw_sig.tolist())
    inf_tensor_2 = model_service.validate_and_preprocess_signal(raw_sig.T.tolist())

    inf_sig_1 = inf_tensor_1.squeeze(0).cpu().numpy()
    inf_sig_2 = inf_tensor_2.squeeze(0).cpu().numpy()

    # Exact bitwise/float32 parity check
    diff_1 = float(np.max(np.abs(inf_sig_1 - train_sig_norm)))
    diff_2 = float(np.max(np.abs(inf_sig_2 - train_sig_norm)))

    assert diff_1 == 0.0, f"Discrepancy between inference and training preprocessing: {diff_1}"
    assert diff_2 == 0.0, f"Discrepancy for transposed input: {diff_2}"
    assert inf_tensor_1.shape == (1, 12, 1000)


def test_prediction_smoke_test_validation_08():
    """
    Re-run deterministic inference on validation record PTB-XL-VAL-08 (ecg_id=8, fold 9).
    Validates output probabilities, binary thresholds, and documents classification errors.
    """
    response = client.post(
        "/predict",
        json={"record_id": "PTB-XL-VAL-08", "apply_calibration": False},
    )
    assert response.status_code == 200
    data = response.json()

    raw_probs = data["raw_probabilities"]
    binary_preds = data["predictions"]

    # Ground truth labels for ECG 8 (SCP: IMI -> superclass MI):
    # NORM: 0, MI: 1, STTC: 0, CD: 0, HYP: 0
    ground_truth = {"NORM": False, "MI": True, "STTC": False, "CD": False, "HYP": False}

    # Verify actual probabilities match deterministic model evaluation on fold 9 record 8
    assert round(raw_probs["NORM"], 4) == 0.8512
    assert round(raw_probs["MI"], 4) == 0.1159
    assert round(raw_probs["STTC"], 4) == 0.0113
    assert round(raw_probs["CD"], 4) == 0.0253
    assert round(raw_probs["HYP"], 4) == 0.0038

    # Explicitly verify known model classification error on this sample:
    # Baseline CNN outputs NORM=True (False Positive) and MI=False (False Negative)
    assert binary_preds["NORM"] is True, "Model predicts NORM=True on record 8"
    assert binary_preds["MI"] is False, "Model predicts MI=False on record 8"
    assert binary_preds["NORM"] != ground_truth["NORM"], "Documented classification error: False Positive NORM"
    assert binary_preds["MI"] != ground_truth["MI"], "Documented classification error: False Negative MI"


