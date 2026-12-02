"""
Versioned Key Encryption Key (KEK) Keyring & DEK Wrapping Helper (Phase 6A).

Supports:
- Backward-compatible single-key configuration via `AES_KEY_B64` (mapped to `v1`).
- Multi-version rotation via `ACTIVE_KEK_VERSION`, `AES_KEYRING_JSON`, and/or
  `AES_KEK_<VERSION>_B64` environment variables.
- Authenticated AES-256-GCM wrapping/unwrapping of per-share 256-bit DEKs bound
  to `(share_id, kek_version)` via AAD.
"""

import base64
import json
import os
import re
from typing import Dict, Optional, Tuple

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from backend.config import ACTIVE_KEK_VERSION, AES_KEYRING_JSON
from ml.security.encryption import AuthenticationError, EncryptionError, KeyConfigError

_KEK_VERSION_RE = re.compile(r"^[a-zA-Z0-9_-]{1,16}$")
_ENV_KEK_PREFIX = "AES_KEK_"
_ENV_KEK_SUFFIX = "_B64"


def _decode_aes256_key(raw_b64: str, source_label: str) -> bytes:
    if not raw_b64 or raw_b64.strip() == "REPLACE_WITH_GENERATED_KEY":
        raise KeyConfigError(f"Key in {source_label} is missing or set to placeholder.")
    try:
        key_bytes = base64.b64decode(raw_b64.strip(), validate=True)
    except Exception as exc:
        raise KeyConfigError(f"Failed to Base64-decode key from {source_label}: {exc}") from exc
    if len(key_bytes) != 32:
        raise KeyConfigError(
            f"Key in {source_label} must be 32 bytes (256 bits), got {len(key_bytes)} bytes."
        )
    return key_bytes


def get_active_kek_version() -> str:
    ver = os.environ.get("ACTIVE_KEK_VERSION", ACTIVE_KEK_VERSION).strip() or "v1"
    if not _KEK_VERSION_RE.match(ver):
        raise KeyConfigError(f"Invalid ACTIVE_KEK_VERSION '{ver}'.")
    return ver


def load_keyring() -> Dict[str, bytes]:
    """Load and validate all configured KEK versions from environment variables."""
    ring: Dict[str, bytes] = {}

    raw_json = os.environ.get("AES_KEYRING_JSON", AES_KEYRING_JSON).strip()
    if raw_json:
        try:
            parsed = json.loads(raw_json)
        except json.JSONDecodeError as exc:
            raise KeyConfigError(f"AES_KEYRING_JSON is not valid JSON: {exc}") from exc
        if not isinstance(parsed, dict):
            raise KeyConfigError("AES_KEYRING_JSON must be a JSON object mapping version -> base64 key.")
        for ver, key_b64 in parsed.items():
            ver_str = str(ver).strip()
            if not _KEK_VERSION_RE.match(ver_str):
                raise KeyConfigError(f"Invalid KEK version identifier '{ver_str}' in AES_KEYRING_JSON.")
            ring[ver_str] = _decode_aes256_key(str(key_b64), f"AES_KEYRING_JSON[{ver_str}]")

    for env_name, env_val in os.environ.items():
        if env_name.startswith(_ENV_KEK_PREFIX) and env_name.endswith(_ENV_KEK_SUFFIX):
            ver_raw = env_name[len(_ENV_KEK_PREFIX) : -len(_ENV_KEK_SUFFIX)].strip().lower()
            if ver_raw:
                if not _KEK_VERSION_RE.match(ver_raw):
                    raise KeyConfigError(f"Invalid KEK version '{ver_raw}' in {env_name}.")
                ring[ver_raw] = _decode_aes256_key(env_val, env_name)

    legacy_b64 = os.environ.get("AES_KEY_B64", "").strip()
    if legacy_b64 and "v1" not in ring:
        ring["v1"] = _decode_aes256_key(legacy_b64, "AES_KEY_B64")

    if not ring:
        raise KeyConfigError(
            "No valid KEK configured. Set AES_KEY_B64 or AES_KEYRING_JSON / AES_KEK_<VER>_B64."
        )
    return ring


def get_kek(kek_version: str) -> bytes:
    """Retrieve the 32-byte KEK for `kek_version`, or raise KeyConfigError if unavailable."""
    ring = load_keyring()
    if kek_version not in ring:
        raise KeyConfigError(f"KEK version '{kek_version}' is not present in active keyring.")
    return ring[kek_version]


def get_active_kek() -> Tuple[str, bytes]:
    """Return `(active_kek_version, key_bytes)` for wrapping new per-share DEKs."""
    active_ver = get_active_kek_version()
    return active_ver, get_kek(active_ver)


def generate_dek() -> bytes:
    """Generate a fresh 256-bit random Data Encryption Key (DEK)."""
    return AESGCM.generate_key(bit_length=256)


def _wrap_aad(share_id: str, kek_version: str) -> bytes:
    return json.dumps(
        {"share_id": share_id, "kek_version": kek_version},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def wrap_dek(
    dek: bytes,
    *,
    share_id: str,
    kek_version: Optional[str] = None,
) -> Tuple[str, str]:
    """Wrap a 32-byte DEK with the specified (or active) KEK using AES-256-GCM."""
    if len(dek) != 32:
        raise EncryptionError(f"DEK must be 32 bytes (256 bits), got {len(dek)} bytes.")
    if kek_version is None:
        used_ver, kek = get_active_kek()
    else:
        used_ver = kek_version
        kek = get_kek(used_ver)

    nonce = os.urandom(12)
    ct = AESGCM(kek).encrypt(nonce, dek, _wrap_aad(share_id, used_ver))
    envelope = {
        "nonce_b64": base64.b64encode(nonce).decode("utf-8"),
        "ciphertext_b64": base64.b64encode(ct).decode("utf-8"),
    }
    wrapped_b64 = base64.b64encode(json.dumps(envelope, separators=(",", ":")).encode("utf-8")).decode(
        "utf-8"
    )
    return used_ver, wrapped_b64


def unwrap_dek(
    wrapped_dek_b64: str,
    *,
    share_id: str,
    kek_version: str,
) -> bytes:
    """Unwrap and authenticate a per-share DEK using `kek_version`."""
    kek = get_kek(kek_version)
    try:
        envelope = json.loads(base64.b64decode(wrapped_dek_b64).decode("utf-8"))
        nonce = base64.b64decode(envelope["nonce_b64"])
        ct = base64.b64decode(envelope["ciphertext_b64"])
    except Exception as exc:
        raise EncryptionError(f"Malformed wrapped DEK envelope: {exc}") from exc

    if len(nonce) != 12 or len(ct) < 16:
        raise EncryptionError("Invalid wrapped DEK nonce or ciphertext length.")

    try:
        dek = AESGCM(kek).decrypt(nonce, ct, _wrap_aad(share_id, kek_version))
    except InvalidTag as exc:
        raise AuthenticationError(
            "Wrapped DEK authentication failed (tampered envelope, wrong share, or wrong KEK)."
        ) from exc

    if len(dek) != 32:
        raise EncryptionError("Unwrapped DEK has invalid length.")
    return dek


def rewrap_dek(
    wrapped_dek_b64: str,
    *,
    share_id: str,
    old_kek_version: str,
    new_kek_version: Optional[str] = None,
) -> Tuple[str, str]:
    """Routine KEK rotation helper: unwrap DEK with old KEK and re-wrap under new/active KEK."""
    dek = unwrap_dek(wrapped_dek_b64, share_id=share_id, kek_version=old_kek_version)
    return wrap_dek(dek, share_id=share_id, kek_version=new_kek_version)
