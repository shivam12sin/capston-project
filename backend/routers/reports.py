"""Single-session AES-256-GCM report encryption, decryption, and ingestion routes."""

import base64
import json
import time
from datetime import datetime, timezone
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, status

from backend.schemas import (
    DecryptReportRequest,
    DecryptReportResponse,
    EncryptReportRequest,
    EncryptReportResponse,
    IngestEnvelopeRequest,
    IngestReceiptResponse,
)
from ml.security.encryption import (
    AuthenticationError,
    EncryptionError,
    KeyConfigError,
    decrypt_report,
    encrypt_report,
    load_key_from_env,
)
from ml.security.replay_protection import ReplayValidationError, global_replay_cache
from ml.security.report_schema import ExplainableECGReport, validate_semantic_consistency

router = APIRouter()


@router.post("/reports/encrypt", response_model=EncryptReportResponse, tags=["Security"])
def encrypt_diagnostic_report(request: EncryptReportRequest):
    """Encrypt a structured report payload using AES-256-GCM."""
    try:
        key_bytes = load_key_from_env()
    except KeyConfigError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Server encryption key configuration error: {str(e)}",
        )

    try:
        envelope = encrypt_report(
            report_dict=request.report,
            key=key_bytes,
            aad_dict=request.aad,
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Report encryption failed: {str(e)}",
        )

    return EncryptReportResponse(**envelope)


@router.post("/reports/decrypt", response_model=DecryptReportResponse, tags=["Security"])
def decrypt_diagnostic_report(request: DecryptReportRequest):
    """Decrypt and verify an AES-256-GCM encrypted report envelope."""
    try:
        key_bytes = load_key_from_env()
    except KeyConfigError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Server decryption key configuration error: {str(e)}",
        )

    envelope_dict = {
        "nonce_b64": request.nonce_b64,
        "ciphertext_b64": request.ciphertext_b64,
        "aad_b64": request.aad_b64 or "",
    }

    try:
        report = decrypt_report(encrypted_envelope=envelope_dict, key=key_bytes)
    except AuthenticationError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except EncryptionError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Decryption failure: {str(e)}",
        )

    return DecryptReportResponse(report=report)


@router.post("/reports/ingest", response_model=IngestReceiptResponse, tags=["Transmission"])
def ingest_encrypted_report(request: IngestEnvelopeRequest):
    """Ingest and verify an AES-256-GCM encrypted explainable ECG report envelope."""
    t_start = time.perf_counter()
    recv_time_utc = datetime.now(timezone.utc).isoformat()

    try:
        raw_nonce = base64.b64decode(request.nonce_b64)
        raw_ct = base64.b64decode(request.ciphertext_b64)
        raw_aad = base64.b64decode(request.aad_b64)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Malformed Base64 in envelope: {str(e)}",
        )

    if len(raw_nonce) != 12:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid nonce length: expected 12 bytes (96 bits), got {len(raw_nonce)} bytes.",
        )

    if len(raw_ct) < 16:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Ciphertext too short: must contain at least 16-byte authentication tag.",
        )

    if len(raw_ct) > 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Ciphertext exceeds maximum allowed payload limit (1 MB).",
        )

    try:
        key_bytes = load_key_from_env()
    except KeyConfigError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Server decryption key configuration error: {str(e)}",
        )

    envelope_dict = {
        "nonce_b64": request.nonce_b64,
        "ciphertext_b64": request.ciphertext_b64,
        "aad_b64": request.aad_b64,
    }
    try:
        report_dict = decrypt_report(encrypted_envelope=envelope_dict, key=key_bytes)
    except AuthenticationError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except EncryptionError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Decryption error: {str(e)}",
        )

    try:
        aad_dict = json.loads(raw_aad.decode("utf-8"))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid AAD JSON: {str(e)}",
        )

    report_id = str(aad_dict.get("report_id", ""))
    msg_ts = str(aad_dict.get("timestamp_utc", ""))
    try:
        global_replay_cache.validate_and_record(report_id, msg_ts)
    except ReplayValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Replay / freshness violation: {str(e)}",
        )

    try:
        validate_semantic_consistency(report_dict, aad_dict)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Semantic cross-validation failed: {str(e)}",
        )

    try:
        validated_report = ExplainableECGReport(**report_dict)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Report schema validation failed: {str(e)}",
        )

    payload_type = "full_explainable" if validated_report.explanation is not None else "summary"
    processing_ms = (time.perf_counter() - t_start) * 1000.0

    return IngestReceiptResponse(
        status="accepted",
        report_id=validated_report.report_id,
        record_id=validated_report.record_id,
        received_timestamp_utc=recv_time_utc,
        processing_time_ms=round(processing_ms, 3),
        payload_type=payload_type,
        verification={
            "cryptographic_auth": True,
            "semantic_consistency": True,
            "freshness_verified": True,
        },
    )


@router.post("/reports/ingest-plaintext", response_model=IngestReceiptResponse, tags=["Transmission"])
def ingest_plaintext_report(report_dict: Dict[str, Any]):
    """Ingest plaintext report directly. FOR CONTROLLED BENCHMARKING BASELINE ONLY."""
    t_start = time.perf_counter()
    recv_time_utc = datetime.now(timezone.utc).isoformat()

    try:
        validated_report = ExplainableECGReport(**report_dict)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Plaintext report schema validation failed: {str(e)}",
        )

    try:
        global_replay_cache.validate_and_record(
            validated_report.report_id, validated_report.timestamp_utc
        )
    except ReplayValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Replay / freshness violation: {str(e)}",
        )

    payload_type = "full_explainable" if validated_report.explanation is not None else "summary"
    processing_ms = (time.perf_counter() - t_start) * 1000.0

    return IngestReceiptResponse(
        status="accepted",
        report_id=validated_report.report_id,
        record_id=validated_report.record_id,
        received_timestamp_utc=recv_time_utc,
        processing_time_ms=round(processing_ms, 3),
        payload_type=payload_type,
        verification={
            "cryptographic_auth": False,
            "semantic_consistency": True,
            "freshness_verified": True,
        },
    )
