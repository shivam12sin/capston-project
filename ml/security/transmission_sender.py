"""
Transmission Sender Module for Explainable ECG Reports.

Handles:
- Deterministic canonical JSON serialization.
- Local AES-256-GCM encryption with fresh 96-bit nonce.
- Canonical Authenticated Additional Data (AAD) generation.
- Dispatch of encrypted envelopes or plaintext baselines over HTTP.
- Fine-grained client-side timing breakdown (serialization, encryption, network, end-to-end).
"""

import time
import json
import base64
import urllib.request
import urllib.error
from typing import Dict, Any, Optional, Tuple

from ml.security.encryption import (
    encrypt_report,
    load_key_from_env,
    KeyConfigError,
    EncryptionError,
)
from ml.security.report_schema import (
    generate_report_aad,
    CURRENT_SCHEMA_VERSION,
)


class TransmissionSender:
    """
    Client-side transmission sender for secure ECG report transmission.
    """

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8000",
        key: Optional[bytes] = None,
    ):
        self.base_url = base_url.rstrip("/")
        if key is not None:
            if len(key) != 32:
                raise KeyConfigError(f"AES key must be exactly 32 bytes, got {len(key)}")
            self.key = key
        else:
            self.key = load_key_from_env()

    @staticmethod
    def serialize_deterministically(data_dict: Dict[str, Any]) -> bytes:
        """Serialize dictionary to deterministic canonical UTF-8 JSON bytes."""
        return json.dumps(data_dict, separators=(",", ":"), sort_keys=True).encode("utf-8")

    def prepare_encrypted_envelope(
        self,
        report_dict: Dict[str, Any],
        custom_aad: Optional[Dict[str, str]] = None,
    ) -> Tuple[Dict[str, str], float, float]:
        """
        Deterministically serialize and locally encrypt a structured report.
        
        Returns:
            (envelope, serialization_time_ms, encryption_time_ms)
        """
        # 1. Deterministic serialization timing
        t0 = time.perf_counter()
        plaintext_bytes = self.serialize_deterministically(report_dict)
        t1 = time.perf_counter()
        t_serialize_ms = (t1 - t0) * 1000.0

        # 2. AAD preparation
        aad_dict = custom_aad if custom_aad is not None else generate_report_aad(report_dict)

        # 3. Encryption timing (reusing pre-serialized plaintext_bytes)
        t2 = time.perf_counter()
        envelope = encrypt_report(
            report_dict=report_dict,
            key=self.key,
            aad_dict=aad_dict,
            plaintext_bytes=plaintext_bytes,
        )
        t3 = time.perf_counter()
        t_encrypt_ms = (t3 - t2) * 1000.0

        return envelope, t_serialize_ms, t_encrypt_ms

    def send_encrypted(
        self,
        report_dict: Dict[str, Any],
        custom_aad: Optional[Dict[str, str]] = None,
        timeout: float = 10.0,
    ) -> Dict[str, Any]:
        """
        Encrypt report and transmit envelope to the receiver endpoint (/reports/ingest).
        """
        t_e2e_start = time.perf_counter()
        envelope, t_ser_ms, t_enc_ms = self.prepare_encrypted_envelope(report_dict, custom_aad)

        t_env_ser_start = time.perf_counter()
        envelope_bytes = self.serialize_deterministically(envelope)
        t_env_ser_end = time.perf_counter()
        t_env_ser_ms = (t_env_ser_end - t_env_ser_start) * 1000.0

        plaintext_bytes = self.serialize_deterministically(report_dict)

        url = f"{self.base_url}/reports/ingest"
        req = urllib.request.Request(
            url,
            data=envelope_bytes,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        t_net_start = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                resp_bytes = resp.read()
                t_net_end = time.perf_counter()
                server_data = json.loads(resp_bytes.decode("utf-8"))
                status_code = resp.status
        except urllib.error.HTTPError as e:
            t_net_end = time.perf_counter()
            err_body = e.read().decode("utf-8", errors="replace")
            server_data = {"error": err_body}
            status_code = e.code
        except Exception as e:
            t_net_end = time.perf_counter()
            server_data = {"error": str(e)}
            status_code = 0

        t_e2e_end = time.perf_counter()
        t_network_ms = (t_net_end - t_net_start) * 1000.0
        t_e2e_observed_ms = (t_e2e_end - t_e2e_start) * 1000.0
        t_e2e_component_sum_ms = t_ser_ms + t_enc_ms + t_env_ser_ms + t_network_ms

        return {
            "mode": "encrypted",
            "status_code": status_code,
            "success": 200 <= status_code < 300,
            "report_id": report_dict.get("report_id"),
            "record_id": report_dict.get("record_id"),
            "plaintext_bytes": len(plaintext_bytes),
            "application_payload_bytes": len(envelope_bytes),
            "wire_payload_bytes": len(envelope_bytes),
            "overhead_bytes": len(envelope_bytes) - len(plaintext_bytes),
            "overhead_percent": ((len(envelope_bytes) - len(plaintext_bytes)) / max(len(plaintext_bytes), 1)) * 100.0,
            "timing_ms": {
                "serialization_report": t_ser_ms,
                "encryption_crypto": t_enc_ms,
                "serialization_envelope": t_env_ser_ms,
                "network_http": t_network_ms,
                "total_e2e_observed": t_e2e_observed_ms,
                "total_e2e_component_sum": t_e2e_component_sum_ms,
                "total_e2e": t_e2e_observed_ms,
            },
            "server_response": server_data,
        }

    def send_plaintext(
        self,
        report_dict: Dict[str, Any],
        timeout: float = 10.0,
    ) -> Dict[str, Any]:
        """
        Transmit unencrypted plaintext report directly to receiver baseline endpoint (/reports/ingest-plaintext).
        FOR CONTROLLED EXPERIMENTAL BENCHMARKS ONLY.
        """
        t_e2e_start = time.perf_counter()
        t0 = time.perf_counter()
        plaintext_bytes = self.serialize_deterministically(report_dict)
        t1 = time.perf_counter()
        t_ser_ms = (t1 - t0) * 1000.0

        url = f"{self.base_url}/reports/ingest-plaintext"
        req = urllib.request.Request(
            url,
            data=plaintext_bytes,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        t_net_start = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                resp_bytes = resp.read()
                t_net_end = time.perf_counter()
                server_data = json.loads(resp_bytes.decode("utf-8"))
                status_code = resp.status
        except urllib.error.HTTPError as e:
            t_net_end = time.perf_counter()
            err_body = e.read().decode("utf-8", errors="replace")
            server_data = {"error": err_body}
            status_code = e.code
        except Exception as e:
            t_net_end = time.perf_counter()
            server_data = {"error": str(e)}
            status_code = 0

        t_e2e_end = time.perf_counter()
        t_network_ms = (t_net_end - t_net_start) * 1000.0
        t_e2e_observed_ms = (t_e2e_end - t_e2e_start) * 1000.0
        t_e2e_component_sum_ms = t_ser_ms + t_network_ms

        return {
            "mode": "plaintext",
            "status_code": status_code,
            "success": 200 <= status_code < 300,
            "report_id": report_dict.get("report_id"),
            "record_id": report_dict.get("record_id"),
            "plaintext_bytes": len(plaintext_bytes),
            "application_payload_bytes": len(plaintext_bytes),
            "wire_payload_bytes": len(plaintext_bytes),
            "overhead_bytes": 0,
            "overhead_percent": 0.0,
            "timing_ms": {
                "serialization_report": t_ser_ms,
                "encryption_crypto": 0.0,
                "serialization_envelope": 0.0,
                "network_http": t_network_ms,
                "total_e2e_observed": t_e2e_observed_ms,
                "total_e2e_component_sum": t_e2e_component_sum_ms,
                "total_e2e": t_e2e_observed_ms,
            },
            "server_response": server_data,
        }
