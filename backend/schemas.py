"""
Pydantic schemas for the ECG Capstone API.
"""

from typing import Dict, List, Optional, Any
from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str = "ok"
    model_loaded: bool
    model_name: str
    device: str
    checkpoint_path: str


class MetadataResponse(BaseModel):
    target_labels: List[str]
    lead_names: List[str]
    sampling_rate_hz: int
    signal_length_samples: int
    model_name: str
    temperature: float
    decision_threshold: float
    disclaimer: str


class PredictRequest(BaseModel):
    signal: Optional[List[List[float]]] = Field(
        None,
        description="12-lead ECG signal. Can be shape (12, 1000) or (1000, 12). Optional if record_id of a supported record is provided."
    )
    record_id: Optional[str] = Field(None, description="Supported local record identifier or custom ID")
    apply_calibration: bool = Field(True, description="Whether to apply temperature scaling")


class PredictResponse(BaseModel):
    record_id: str
    raw_probabilities: Dict[str, float]
    calibrated_probabilities: Dict[str, float]
    predictions: Dict[str, bool]
    decision_threshold: float
    latency_ms: float
    timestamp_utc: str
    model_name: str
    disclaimer: str


class ExplainRequest(BaseModel):
    signal: Optional[List[List[float]]] = Field(
        None,
        description="12-lead ECG signal. Shape (12, 1000) or (1000, 12). Optional if record_id of a supported record is provided."
    )
    target_class: str = Field(
        ...,
        description="Target class for Grad-CAM. Must be one of ['NORM', 'MI', 'STTC', 'CD', 'HYP']."
    )
    record_id: Optional[str] = Field(None, description="Supported local record identifier or custom ID")


class ExplainResponse(BaseModel):
    record_id: str
    target_class: str
    heatmap: List[float] = Field(..., description="1,000-sample temporal heatmap in [0, 1]")
    sampling_rate_hz: int = 100
    peak_activation_time_s: float
    top_lead_summary: Dict[str, Any]
    disclaimer: str


class EncryptReportRequest(BaseModel):
    report: Dict[str, Any] = Field(..., description="Diagnostic report payload to encrypt")
    aad: Optional[Dict[str, str]] = Field(None, description="Optional associated data for authentication")


class EncryptReportResponse(BaseModel):
    nonce_b64: str
    ciphertext_b64: str
    aad_b64: str
    schema_version: str


class DecryptReportRequest(BaseModel):
    nonce_b64: str = Field(..., description="Base64 96-bit initialization nonce")
    ciphertext_b64: str = Field(..., description="Base64 AES-GCM ciphertext + tag")
    aad_b64: Optional[str] = Field("", description="Base64 associated authenticated data")


class DecryptReportResponse(BaseModel):
    report: Dict[str, Any]


class IngestEnvelopeRequest(BaseModel):
    schema_version: str = Field(..., description="Envelope schema version")
    nonce_b64: str = Field(..., description="Base64 96-bit nonce (12 bytes)")
    ciphertext_b64: str = Field(..., description="Base64 AES-GCM ciphertext + 16-byte tag")
    aad_b64: str = Field(..., description="Base64 Authenticated Additional Data")


class IngestReceiptResponse(BaseModel):
    status: str = Field("accepted", description="Ingestion processing status")
    report_id: str = Field(..., description="Report UUID identifier")
    record_id: str = Field(..., description="ECG record identifier")
    received_timestamp_utc: str = Field(..., description="Server reception ISO timestamp")
    processing_time_ms: float = Field(..., description="Server verification & processing time in milliseconds")
    payload_type: str = Field(..., description="'full_explainable' or 'summary'")
    verification: Dict[str, bool] = Field(
        default_factory=dict,
        description="Verification flags (cryptographic_auth, semantic_consistency, freshness_verified)",
    )


class DemoRecord(BaseModel):
    record_id: str
    ptbxl_ecg_id: int
    description: str
    leads: List[str]
    sampling_rate_hz: int
    num_samples: int
    ground_truth: Dict[str, bool]
    waveform: List[List[float]]
    disclaimer: str
