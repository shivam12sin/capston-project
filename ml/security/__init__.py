"""
Security and cryptographic modules for the ECG Capstone Project.
"""

from ml.security.encryption import (
    generate_key_b64,
    load_key_from_env,
    build_report_payload,
    encrypt_report,
    decrypt_report,
    benchmark_encryption,
    EncryptionError,
    AuthenticationError,
    KeyConfigError,
)

__all__ = [
    "generate_key_b64",
    "load_key_from_env",
    "build_report_payload",
    "encrypt_report",
    "decrypt_report",
    "benchmark_encryption",
    "EncryptionError",
    "AuthenticationError",
    "KeyConfigError",
]
