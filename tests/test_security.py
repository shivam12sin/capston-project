"""
Tests for AES-256-GCM Secure Report Encryption (ml.security.encryption).
"""

import base64
import pytest
from ml.security.encryption import (
    generate_key_b64,
    load_key_from_env,
    build_report_payload,
    encrypt_report,
    decrypt_report,
    benchmark_encryption,
    AuthenticationError,
    KeyConfigError,
    EncryptionError,
)


@pytest.fixture
def sample_report():
    return build_report_payload(
        record_id="ecg_val_00008",
        probabilities={"NORM": 0.05, "MI": 0.88, "STTC": 0.12, "CD": 0.02, "HYP": 0.01},
        predictions={"NORM": False, "MI": True, "STTC": False, "CD": False, "HYP": False},
        model_name="Baseline 1D CNN",
        calibrated=True,
        temperature=1.113,
        explainability_summary={"top_activating_lead": "V2", "peak_activation_time_s": 4.2},
    )


@pytest.fixture
def aes_key():
    key_b64 = generate_key_b64()
    return base64.b64decode(key_b64)


def test_key_generation():
    key_b64 = generate_key_b64()
    key_bytes = base64.b64decode(key_b64)
    assert len(key_bytes) == 32  # 256 bits


def test_encrypt_decrypt_roundtrip(sample_report, aes_key):
    envelope = encrypt_report(sample_report, aes_key)
    assert "nonce_b64" in envelope
    assert "ciphertext_b64" in envelope

    decrypted = decrypt_report(envelope, aes_key)
    assert decrypted["record_id"] == sample_report["record_id"]
    assert decrypted["probabilities"] == sample_report["probabilities"]
    assert decrypted["predictions"] == sample_report["predictions"]
    assert decrypted["model_metadata"] == sample_report["model_metadata"]


def test_tamper_ciphertext_detection(sample_report, aes_key):
    envelope = encrypt_report(sample_report, aes_key)
    raw_ct = bytearray(base64.b64decode(envelope["ciphertext_b64"]))
    # Flip one bit in ciphertext
    raw_ct[5] ^= 0x01
    envelope["ciphertext_b64"] = base64.b64encode(raw_ct).decode("utf-8")

    with pytest.raises(AuthenticationError):
        decrypt_report(envelope, aes_key)


def test_tamper_nonce_detection(sample_report, aes_key):
    envelope = encrypt_report(sample_report, aes_key)
    raw_nonce = bytearray(base64.b64decode(envelope["nonce_b64"]))
    # Flip one bit in nonce
    raw_nonce[0] ^= 0xFF
    envelope["nonce_b64"] = base64.b64encode(raw_nonce).decode("utf-8")

    with pytest.raises(AuthenticationError):
        decrypt_report(envelope, aes_key)


def test_aad_binding_and_tamper_detection(sample_report, aes_key):
    aad = {"schema": "1.0.0", "hospital_id": "ST_PETERS"}
    envelope = encrypt_report(sample_report, aes_key, aad_dict=aad)
    
    # Decrypt with matching AAD succeeds
    decrypted = decrypt_report(envelope, aes_key)
    assert decrypted["record_id"] == sample_report["record_id"]

    # Tamper with AAD
    raw_aad = bytearray(base64.b64decode(envelope["aad_b64"]))
    raw_aad[2] ^= 0x01
    envelope["aad_b64"] = base64.b64encode(raw_aad).decode("utf-8")

    with pytest.raises(AuthenticationError):
        decrypt_report(envelope, aes_key)


def test_nonce_uniqueness_across_encryptions(sample_report, aes_key):
    nonces = set()
    n_encryptions = 100
    for _ in range(n_encryptions):
        envelope = encrypt_report(sample_report, aes_key)
        nonces.add(envelope["nonce_b64"])
    # NIST SP 800-38D requirement: zero nonce collisions
    assert len(nonces) == n_encryptions


def test_invalid_key_length_rejected(sample_report):
    short_key = b"short_16_byte_k!"
    with pytest.raises(KeyConfigError):
        encrypt_report(sample_report, short_key)

    envelope = {"nonce_b64": base64.b64encode(b"0" * 12).decode(), "ciphertext_b64": "abc"}
    with pytest.raises(KeyConfigError):
        decrypt_report(envelope, short_key)


def test_benchmark_execution(sample_report, aes_key):
    benchmark_res = benchmark_encryption(sample_report, aes_key, n_trials=50)
    assert benchmark_res["n_trials"] == 50
    assert benchmark_res["tag_overhead_bytes"] == 16  # GCM 128-bit tag
    assert benchmark_res["encryption_latency_ms"]["mean"] > 0
    assert benchmark_res["decryption_latency_ms"]["mean"] > 0
