"""
FastAPI Backend Application for End-to-End ECG Deep Learning Analysis.

Features:
- 12-lead ECG inference with calibrated probabilities
- Class-specific temporal Grad-CAM explanations
- AES-256-GCM authenticated report encryption and tamper detection
- Demo record loading for prototype testing
"""

import os
import time
import json
import base64
from datetime import datetime, timezone
from typing import List, Dict, Any

from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware

from backend.config import (
    MODEL_NAME,
    TEMPERATURE,
    DECISION_THRESHOLD,
    TARGET_LABELS,
    LEAD_NAMES,
    SAMPLING_RATE_HZ,
    EXPECTED_SIGNAL_LENGTH,
    CORS_ORIGINS,
    CHECKPOINT_PATH,
)
from backend.schemas import (
    HealthResponse,
    MetadataResponse,
    PredictRequest,
    PredictResponse,
    ExplainRequest,
    ExplainResponse,
    EncryptReportRequest,
    EncryptReportResponse,
    DecryptReportRequest,
    DecryptReportResponse,
    IngestEnvelopeRequest,
    IngestReceiptResponse,
    DemoRecord,
)
from backend.model_service import ModelService
from ml.security.encryption import (
    encrypt_report,
    decrypt_report,
    generate_key_b64,
    load_key_from_env,
    AuthenticationError,
    KeyConfigError,
    EncryptionError,
)
from ml.security.replay_protection import global_replay_cache, ReplayValidationError
from ml.security.report_schema import (
    validate_semantic_consistency,
    ExplainableECGReport,
)

# Initialize FastAPI App
app = FastAPI(
    title="ECG Capstone Deep Learning API",
    description="End-to-end 12-lead ECG analysis prototype with calibrated multi-label prediction, Grad-CAM attribution, and AES-256-GCM secure reports.",
    version="1.0.0",
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize Model Service
model_service = ModelService(checkpoint_path=CHECKPOINT_PATH)


@app.get("/health", response_model=HealthResponse, tags=["System"])
def get_health():
    """Service health and model load state (never leaks secrets)."""
    return HealthResponse(
        status="ok",
        model_loaded=model_service.model_loaded,
        model_name=MODEL_NAME,
        device=str(model_service.device),
        checkpoint_path=os.path.basename(CHECKPOINT_PATH),
    )


@app.get("/metadata", response_model=MetadataResponse, tags=["System"])
def get_metadata():
    """Task metadata, label configuration, and research disclaimer."""
    return MetadataResponse(
        target_labels=TARGET_LABELS,
        lead_names=LEAD_NAMES,
        sampling_rate_hz=SAMPLING_RATE_HZ,
        signal_length_samples=EXPECTED_SIGNAL_LENGTH,
        model_name=MODEL_NAME,
        temperature=TEMPERATURE,
        decision_threshold=DECISION_THRESHOLD,
        disclaimer="Research and educational prototype only. Not for clinical diagnostic use or patient care decisions.",
    )


@app.post("/predict", response_model=PredictResponse, tags=["Inference"])
def predict(request: PredictRequest):
    """
    Run multi-label inference on a 12-lead ECG signal or supported record ID.
    
    Accepts 12-lead waveform array or supported record_id. Returns raw and calibrated probabilities.
    """
    try:
        raw_probs, cal_probs, preds, latency, resolved_id = model_service.predict(
            raw_signal=request.signal,
            record_id=request.record_id,
            apply_calibration=request.apply_calibration,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Inference error: {str(e)}",
        )

    return PredictResponse(
        record_id=resolved_id,
        raw_probabilities=raw_probs,
        calibrated_probabilities=cal_probs,
        predictions=preds,
        decision_threshold=model_service.threshold,
        latency_ms=round(latency, 2),
        timestamp_utc=datetime.now(timezone.utc).isoformat(),
        model_name=MODEL_NAME,
        disclaimer="Research and educational prototype only. Not for clinical use.",
    )


@app.post("/explain", response_model=ExplainResponse, tags=["Explainability"])
def explain(request: ExplainRequest):
    """
    Generate class-specific 1D temporal Grad-CAM heatmap.
    
    Produces 1,000 temporal activation points in [0, 1] aligned with the ECG signal.
    """
    try:
        heatmap, peak_time_s, summary, resolved_id = model_service.explain(
            raw_signal=request.signal,
            record_id=request.record_id,
            target_class=request.target_class,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Grad-CAM generation error: {str(e)}",
        )

    return ExplainResponse(
        record_id=resolved_id,
        target_class=request.target_class,
        heatmap=heatmap,
        sampling_rate_hz=SAMPLING_RATE_HZ,
        peak_activation_time_s=peak_time_s,
        top_lead_summary=summary,
        disclaimer="Temporal Grad-CAM highlights model feature activation density; it does NOT constitute clinical validation or medical diagnosis.",
    )


@app.post("/reports/encrypt", response_model=EncryptReportResponse, tags=["Security"])
def encrypt_diagnostic_report(request: EncryptReportRequest):
    """
    Encrypt a structured report payload using AES-256-GCM.
    
    Uses server-side key loaded from environment and generates a fresh 96-bit nonce.
    Secret key is never accepted in request bodies, sent to browsers, or printed in logs.
    """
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


@app.post("/reports/decrypt", response_model=DecryptReportResponse, tags=["Security"])
def decrypt_diagnostic_report(request: DecryptReportRequest):
    """
    Decrypt and verify an AES-256-GCM encrypted report envelope.
    
    Uses configured server-side key. Rejects any ciphertext tampering, nonce modification,
    or authenticated additional data (AAD) corruption with an authentication error.
    """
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
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except EncryptionError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Decryption failure: {str(e)}",
        )

    return DecryptReportResponse(report=report)


@app.post("/reports/ingest", response_model=IngestReceiptResponse, tags=["Transmission"])
def ingest_encrypted_report(request: IngestEnvelopeRequest):
    """
    Ingest and verify an AES-256-GCM encrypted explainable ECG report envelope.
    
    Performs:
    1. Envelope length and structural validation.
    2. Replay protection and freshness validation.
    3. Server-managed key retrieval and cryptographic AEAD authentication.
    4. Semantic cross-validation between authenticated AAD and decrypted payload.
    5. Full explainable report schema validation.
    6. Minimal safe receipt generation (never returns plaintext payload or secret keys).
    """
    t_start = time.perf_counter()
    recv_time_utc = datetime.now(timezone.utc).isoformat()

    # 1. Structural and length limit validation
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

    if len(raw_ct) > 1024 * 1024:  # 1 MB limit
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Ciphertext exceeds maximum allowed payload limit (1 MB).",
        )

    # 2. Server-managed key retrieval
    try:
        key_bytes = load_key_from_env()
    except KeyConfigError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Server decryption key configuration error: {str(e)}",
        )

    # 3. Cryptographic AEAD authentication and decryption
    envelope_dict = {
        "nonce_b64": request.nonce_b64,
        "ciphertext_b64": request.ciphertext_b64,
        "aad_b64": request.aad_b64,
    }
    try:
        report_dict = decrypt_report(encrypted_envelope=envelope_dict, key=key_bytes)
    except AuthenticationError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except EncryptionError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Decryption error: {str(e)}",
        )

    # 4. Decode authenticated AAD
    try:
        aad_dict = json.loads(raw_aad.decode("utf-8"))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid AAD JSON: {str(e)}",
        )

    # 5. Freshness and replay check
    report_id = str(aad_dict.get("report_id", ""))
    msg_ts = str(aad_dict.get("timestamp_utc", ""))
    try:
        global_replay_cache.validate_and_record(report_id, msg_ts)
    except ReplayValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Replay / freshness violation: {str(e)}",
        )

    # 5. Semantic cross-validation
    try:
        validate_semantic_consistency(report_dict, aad_dict)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Semantic cross-validation failed: {str(e)}",
        )

    # 6. Schema validation
    try:
        validated_report = ExplainableECGReport(**report_dict)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Report schema validation failed: {str(e)}",
        )

    payload_type = "full_explainable" if validated_report.explanation is not None else "summary"
    t_end = time.perf_counter()
    processing_ms = (t_end - t_start) * 1000.0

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


@app.post("/reports/ingest-plaintext", response_model=IngestReceiptResponse, tags=["Transmission"])
def ingest_plaintext_report(report_dict: Dict[str, Any]):
    """
    Ingest plaintext report directly.
    FOR CONTROLLED BENCHMARKING BASELINE ONLY.
    """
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
        global_replay_cache.validate_and_record(validated_report.report_id, validated_report.timestamp_utc)
    except ReplayValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Replay / freshness violation: {str(e)}",
        )

    payload_type = "full_explainable" if validated_report.explanation is not None else "summary"
    t_end = time.perf_counter()
    processing_ms = (t_end - t_start) * 1000.0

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


@app.get("/records/demo", response_model=List[DemoRecord], tags=["Demo"])
def get_demo_records():
    """Retrieve pre-extracted PTB-XL validation records (clearly labelled demo data)."""
    records = model_service.get_demo_records()
    return records
