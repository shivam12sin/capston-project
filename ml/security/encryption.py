"""
ECG Capstone Security Module: AES-256-GCM Report Encryption.

Conforms to NIST SP 800-38D recommendations:
- Key: 256-bit (32 bytes) symmetric key loaded strictly from environment.
- Nonce: Fresh, cryptographically secure 96-bit (12 bytes) IV generated per encryption.
- Tag: 128-bit (16 bytes) authentication tag automatically managed by AESGCM.
- Authenticated Additional Data (AAD): Binds non-secret metadata (schema, record ID).

SECURITY BOUNDARY & LIMITATIONS:
- AES-256-GCM provides symmetric Authenticated Encryption with Associated Data (AEAD)
  guaranteeing payload confidentiality and ciphertext/AAD integrity and authenticity at rest.
- AES-256-GCM alone DOES NOT provide Transport Layer Security (TLS/HTTPS for transit),
  network-level endpoint authentication, identity management, or user authorization (RBAC).
- In any production deployment, TLS 1.3 must protect all network communication,
  and dedicated authentication/authorization services must enforce access controls.

RESEARCH PROTOTYPE ONLY — NOT FOR CLINICAL PRODUCTION DEPLOYMENT.
"""

import os
import json
import base64
import time
from typing import Dict, Any, Optional, Tuple
from datetime import datetime, timezone
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag


class EncryptionError(Exception):
    """Base exception for encryption/decryption failures."""
    pass


class AuthenticationError(EncryptionError):
    """Raised when authentication tag verification fails (tampering detected)."""
    pass


class KeyConfigError(EncryptionError):
    """Raised when encryption key is missing or invalid."""
    pass


def generate_key_b64() -> str:
    """Generate a random 256-bit (32-byte) key as a Base64-encoded string."""
    key = AESGCM.generate_key(bit_length=256)
    return base64.b64encode(key).decode("utf-8")


def load_key_from_env(env_var: str = "AES_KEY_B64") -> bytes:
    """
    Load and decode a 256-bit key from the specified environment variable.
    
    Raises:
        KeyConfigError if missing or not 32 bytes (256 bits).
    """
    key_b64 = os.environ.get(env_var)
    if not key_b64 or key_b64 == "REPLACE_WITH_GENERATED_KEY":
        raise KeyConfigError(
            f"Environment variable {env_var} is not configured with a valid Base64 key."
        )
    try:
        key_bytes = base64.b64decode(key_b64)
    except Exception as e:
        raise KeyConfigError(f"Failed to Base64-decode {env_var}: {str(e)}")

    if len(key_bytes) != 32:
        raise KeyConfigError(
            f"Key in {env_var} must be 32 bytes (256 bits), got {len(key_bytes)} bytes."
        )
    return key_bytes


def build_report_payload(
    record_id: str,
    probabilities: Dict[str, float],
    predictions: Dict[str, bool],
    model_name: str,
    calibrated: bool = True,
    temperature: Optional[float] = None,
    explainability_summary: Optional[Dict[str, Any]] = None,
    schema_version: str = "1.0.0",
) -> Dict[str, Any]:
    """
    Build a standard structured ECG diagnostic report payload.
    
    Strictly avoids PHI/personal data. Includes clear clinical disclaimer.
    """
    return {
        "schema_version": schema_version,
        "record_id": str(record_id),
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "model_metadata": {
            "model_name": model_name,
            "calibrated": calibrated,
            "temperature": temperature,
            "target_labels": ["NORM", "MI", "STTC", "CD", "HYP"],
            "decision_threshold": 0.5,
        },
        "probabilities": {k: float(v) for k, v in probabilities.items()},
        "predictions": {k: bool(v) for k, v in predictions.items()},
        "explainability_summary": explainability_summary or {},
        "disclaimer": "Research and education prototype only. Not for clinical use or diagnostic decision-making.",
    }


def encrypt_report(
    report_dict: Dict[str, Any],
    key: bytes,
    aad_dict: Optional[Dict[str, str]] = None,
    plaintext_bytes: Optional[bytes] = None,
) -> Dict[str, str]:
    """
    Encrypt a structured report payload using AES-256-GCM.
    
    Args:
        report_dict: JSON-serializable report dictionary.
        key: 32-byte (256-bit) AES key.
        aad_dict: Optional metadata dictionary to bind as Authenticated Additional Data.
        plaintext_bytes: Optional pre-serialized UTF-8 JSON bytes of report_dict to avoid re-serialization.
        
    Returns:
        Dictionary with:
            - "nonce_b64": Base64-encoded 12-byte nonce (freshly generated)
            - "ciphertext_b64": Base64-encoded ciphertext + 16-byte authentication tag
            - "aad_b64": Base64-encoded AAD bytes (if provided, else empty string)
            - "schema_version": Schema version from report
            
    Raises:
        KeyConfigError: If key length != 32 bytes.
        EncryptionError: If JSON serialization or encryption fails.
    """
    if len(key) != 32:
        raise KeyConfigError(f"AES-256 key must be exactly 32 bytes, got {len(key)} bytes.")

    if plaintext_bytes is None:
        try:
            plaintext_bytes = json.dumps(report_dict, separators=(",", ":")).encode("utf-8")
        except Exception as e:
            raise EncryptionError(f"Failed to serialize report to JSON: {str(e)}")

    # NIST SP 800-38D: 96-bit (12 bytes) fresh cryptographically random nonce
    nonce = os.urandom(12)

    aad_bytes = b""
    if aad_dict:
        try:
            aad_bytes = json.dumps(aad_dict, sort_keys=True, separators=(",", ":")).encode("utf-8")
        except Exception as e:
            raise EncryptionError(f"Failed to serialize AAD to JSON: {str(e)}")

    try:
        aesgcm = AESGCM(key)
        # AESGCM.encrypt appends 16-byte authentication tag to ciphertext
        ciphertext_with_tag = aesgcm.encrypt(nonce, plaintext_bytes, aad_bytes if aad_bytes else None)
    except Exception as e:
        raise EncryptionError(f"AES-GCM encryption failed: {str(e)}")

    return {
        "nonce_b64": base64.b64encode(nonce).decode("utf-8"),
        "ciphertext_b64": base64.b64encode(ciphertext_with_tag).decode("utf-8"),
        "aad_b64": base64.b64encode(aad_bytes).decode("utf-8") if aad_bytes else "",
        "schema_version": report_dict.get("schema_version", "1.0.0"),
    }


def decrypt_report(
    encrypted_envelope: Dict[str, str],
    key: bytes,
) -> Dict[str, Any]:
    """
    Decrypt and authenticate an AES-256-GCM encrypted report envelope.
    
    Args:
        encrypted_envelope: Dict containing "nonce_b64", "ciphertext_b64", and optional "aad_b64".
        key: 32-byte (256-bit) AES key.
        
    Returns:
        Original decrypted report dictionary.
        
    Raises:
        KeyConfigError: If key length != 32 bytes.
        AuthenticationError: If ciphertext, nonce, tag, or AAD has been modified/tampered.
        EncryptionError: If base64 decoding or JSON parsing fails.
    """
    if len(key) != 32:
        raise KeyConfigError(f"AES-256 key must be exactly 32 bytes, got {len(key)} bytes.")

    try:
        nonce = base64.b64decode(encrypted_envelope["nonce_b64"])
        ciphertext_with_tag = base64.b64decode(encrypted_envelope["ciphertext_b64"])
    except (KeyError, ValueError) as e:
        raise EncryptionError(f"Malformed encrypted envelope: {str(e)}")

    if len(nonce) != 12:
        raise EncryptionError(f"Invalid nonce length: expected 12 bytes, got {len(nonce)} bytes.")

    aad_bytes = None
    aad_b64 = encrypted_envelope.get("aad_b64", "")
    if aad_b64:
        try:
            aad_bytes = base64.b64decode(aad_b64)
        except Exception as e:
            raise EncryptionError(f"Failed to decode AAD: {str(e)}")

    aesgcm = AESGCM(key)
    try:
        plaintext_bytes = aesgcm.decrypt(nonce, ciphertext_with_tag, aad_bytes)
    except InvalidTag:
        # Crucial security guarantee: fail securely, never expose plaintext on tag mismatch
        raise AuthenticationError(
            "Authentication tag verification failed: The report ciphertext, nonce, or authenticated data has been tampered with or corrupted."
        )
    except Exception as e:
        raise EncryptionError(f"Decryption error: {str(e)}")

    try:
        return json.loads(plaintext_bytes.decode("utf-8"))
    except Exception as e:
        raise EncryptionError(f"Decrypted data is not valid JSON: {str(e)}")


def benchmark_encryption(
    sample_report: Dict[str, Any],
    key: bytes,
    n_trials: int = 1000,
) -> Dict[str, Any]:
    """
    Benchmark AES-256-GCM encryption and decryption latency across repeated trials.
    """
    import numpy as np

    enc_latencies = []
    dec_latencies = []
    envelope = None

    for _ in range(n_trials):
        t0 = time.perf_counter()
        envelope = encrypt_report(sample_report, key)
        t1 = time.perf_counter()
        enc_latencies.append((t1 - t0) * 1000.0)  # ms

        t2 = time.perf_counter()
        _ = decrypt_report(envelope, key)
        t3 = time.perf_counter()
        dec_latencies.append((t3 - t2) * 1000.0)  # ms

    minified_plaintext = json.dumps(sample_report, separators=(",", ":")).encode("utf-8")
    plaintext_size = len(minified_plaintext)
    ciphertext_size = len(base64.b64decode(envelope["ciphertext_b64"]))

    return {
        "n_trials": n_trials,
        "plaintext_bytes": plaintext_size,
        "ciphertext_bytes": ciphertext_size,
        "tag_overhead_bytes": ciphertext_size - plaintext_size,
        "encryption_latency_ms": {
            "mean": float(np.mean(enc_latencies)),
            "std": float(np.std(enc_latencies)),
            "p50": float(np.median(enc_latencies)),
            "p95": float(np.percentile(enc_latencies, 95)),
            "min": float(np.min(enc_latencies)),
            "max": float(np.max(enc_latencies)),
        },
        "decryption_latency_ms": {
            "mean": float(np.mean(dec_latencies)),
            "std": float(np.std(dec_latencies)),
            "p50": float(np.median(dec_latencies)),
            "p95": float(np.percentile(dec_latencies, 95)),
            "min": float(np.min(dec_latencies)),
            "max": float(np.max(dec_latencies)),
        },
    }
