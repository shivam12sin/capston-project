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


# --- Multi-Doctor Authentication & Sharing Schemas ---


class DoctorRegisterRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    full_name: str = Field(..., min_length=2, max_length=120)
    specialty: str = Field("", max_length=120)
    password: str = Field(..., min_length=8, max_length=200)
    confirm_password: Optional[str] = Field(None, max_length=200)


class DoctorLoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=1, max_length=200)


class DoctorProfileUpdateRequest(BaseModel):
    full_name: Optional[str] = Field(None, min_length=2, max_length=120)
    specialty: Optional[str] = Field(None, max_length=120)


class DoctorProfile(BaseModel):
    id: str
    email: str
    full_name: str
    specialty: str
    email_verified: bool = False
    created_at_utc: str


class DoctorDirectoryEntry(BaseModel):
    id: str
    email: str
    full_name: str
    specialty: str


class AuthResponse(BaseModel):
    token: str
    expires_at_utc: str
    csrf_token: Optional[str] = None
    doctor: DoctorProfile


class ShareReportRequest(BaseModel):
    recipient_doctor_id: str = Field(..., min_length=1)
    report: Dict[str, Any] = Field(..., description="ExplainableECGReport v2.0.0 payload")


class SharedReportSummary(BaseModel):
    report_id: str
    record_id: str
    sender_doctor_id: str
    sender_name: str
    sender_email: str
    recipient_doctor_id: str
    recipient_name: str
    recipient_email: str
    schema_version: str
    payload_type: str
    target_class: str
    status: str
    sent_at_utc: str
    acknowledged_at_utc: Optional[str] = None


class SharedReportDecryptResponse(BaseModel):
    metadata: SharedReportSummary
    report: Dict[str, Any]
    verification: Dict[str, bool]


class AcknowledgeReportResponse(BaseModel):
    report_id: str
    status: str
    acknowledged_at_utc: str


class AuditEventResponse(BaseModel):
    id: int
    event_type: str
    actor_doctor_id: Optional[str] = None
    report_id: Optional[str] = None
    detail: Optional[str] = None
    created_at_utc: str


# --- Phase 3: Clinic & Patient Management Schemas ---


class ClinicCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=160)
    description: Optional[str] = Field(None, max_length=500)


class ClinicUpdateRequest(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=160)
    description: Optional[str] = Field(None, max_length=500)


class ClinicResponse(BaseModel):
    id: str
    name: str
    description: Optional[str] = None
    created_by_doctor_id: str
    my_role: str
    member_count: int
    created_at_utc: str
    updated_at_utc: Optional[str] = None


# --- Phase 6B: Secure Doctor-to-Doctor Report Sharing Schemas ---


class ReportShareCreateRequest(BaseModel):
    recipient_email: Optional[str] = Field(None, min_length=3, max_length=254)
    recipient_doctor_id: Optional[str] = Field(None, min_length=1, max_length=64)
    share_note: Optional[str] = Field(None, max_length=1000)
    include_pdf: bool = True
    expires_in_hours: Optional[int] = Field(None, ge=1, le=720)
    expires_at_utc: Optional[str] = Field(None, max_length=64)
    idempotency_key: str = Field(..., min_length=8, max_length=128)


class ReportShareRevokeRequest(BaseModel):
    expected_version: int = Field(..., ge=1)


class ReportShareResponse(BaseModel):
    share_id: str
    medical_report_id: Optional[str] = None
    source_clinic_id: Optional[str] = None
    sender_doctor_id: str
    sender_name: Optional[str] = None
    sender_email: Optional[str] = None
    recipient_doctor_id: str
    recipient_name: Optional[str] = None
    recipient_email: Optional[str] = None
    report_version_snapshot: Optional[int] = None
    report_pdf_checksum_sha256: Optional[str] = None
    include_pdf: bool
    share_note: Optional[str] = None
    status: str
    version: int
    sent_at_utc: str
    expires_at_utc: Optional[str] = None
    acknowledged_at_utc: Optional[str] = None
    revoked_at_utc: Optional[str] = None
    revoked_by_doctor_id: Optional[str] = None
    last_accessed_at_utc: Optional[str] = None


class ReportShareOpenResponse(BaseModel):
    share: ReportShareResponse
    snapshot: Dict[str, Any]
    verification: Dict[str, Any]


class ClinicMemberAddRequest(BaseModel):
    email: Optional[str] = Field(None, min_length=3, max_length=254)
    doctor_id: Optional[str] = Field(None, min_length=1, max_length=64)
    role: str = Field("DOCTOR", description="Target clinic role: ADMIN or DOCTOR")


class ClinicMemberResponse(BaseModel):
    membership_id: str
    clinic_id: str
    doctor_id: str
    full_name: str
    email: str
    specialty: str
    role: str
    status: str
    joined_at_utc: str


class PatientCreateRequest(BaseModel):
    patient_code: str = Field(..., min_length=1, max_length=64)
    full_name: str = Field(..., min_length=2, max_length=160)
    date_of_birth: Optional[str] = Field(None, max_length=32)
    sex: Optional[str] = Field(None, max_length=16)
    notes: Optional[str] = Field(None, max_length=2000)


class PatientUpdateRequest(BaseModel):
    full_name: Optional[str] = Field(None, min_length=2, max_length=160)
    date_of_birth: Optional[str] = Field(None, max_length=32)
    sex: Optional[str] = Field(None, max_length=16)
    notes: Optional[str] = Field(None, max_length=2000)


class PatientResponse(BaseModel):
    id: str
    clinic_id: str
    created_by_doctor_id: str
    patient_code: str
    full_name: str
    date_of_birth: Optional[str] = None
    sex: Optional[str] = None
    notes: Optional[str] = None
    is_archived: bool
    archived_at_utc: Optional[str] = None
    created_at_utc: str
    updated_at_utc: Optional[str] = None


# --- Phase 6B: Secure Doctor-to-Doctor Report Sharing Schemas ---


class ReportShareCreateRequest(BaseModel):
    recipient_email: Optional[str] = Field(None, min_length=3, max_length=254)
    recipient_doctor_id: Optional[str] = Field(None, min_length=1, max_length=64)
    share_note: Optional[str] = Field(None, max_length=1000)
    include_pdf: bool = True
    expires_in_hours: Optional[int] = Field(None, ge=1, le=720)
    expires_at_utc: Optional[str] = Field(None, max_length=64)
    idempotency_key: str = Field(..., min_length=8, max_length=128)


class ReportShareRevokeRequest(BaseModel):
    expected_version: int = Field(..., ge=1)


class ReportShareResponse(BaseModel):
    share_id: str
    medical_report_id: Optional[str] = None
    source_clinic_id: Optional[str] = None
    sender_doctor_id: str
    sender_name: Optional[str] = None
    sender_email: Optional[str] = None
    recipient_doctor_id: str
    recipient_name: Optional[str] = None
    recipient_email: Optional[str] = None
    report_version_snapshot: Optional[int] = None
    report_pdf_checksum_sha256: Optional[str] = None
    include_pdf: bool
    share_note: Optional[str] = None
    status: str
    version: int
    sent_at_utc: str
    expires_at_utc: Optional[str] = None
    acknowledged_at_utc: Optional[str] = None
    revoked_at_utc: Optional[str] = None
    revoked_by_doctor_id: Optional[str] = None
    last_accessed_at_utc: Optional[str] = None


class ReportShareOpenResponse(BaseModel):
    share: ReportShareResponse
    snapshot: Dict[str, Any]
    verification: Dict[str, Any]


class PatientListResponse(BaseModel):
    items: List[PatientResponse]
    total: int
    page: int
    page_size: int
    clinic_id: str


# --- Phase 4A: ECG Study Ingestion & Storage Schemas ---


class ECGStudyResponse(BaseModel):
    id: str
    patient_id: str
    clinic_id: str
    uploaded_by_doctor_id: str
    record_label: str
    original_filename: str
    source_format: str
    content_type: str
    file_size_bytes: int
    sampling_rate_hz: int
    num_samples: int
    checksum_sha256: str
    ai_analyzable: bool
    validation_status: str
    warnings: List[str] = Field(default_factory=list)
    recording_metadata: Dict[str, Any] = Field(default_factory=dict)
    status: str
    created_at_utc: str


class StudyWaveformResponse(BaseModel):
    study_id: str
    leads: List[str]
    sampling_rate_hz: int
    num_samples: int
    waveform: List[List[float]]


# --- Phase 4B: Persistent AI Analysis & Grad-CAM Schemas ---


class AnalysisRunRequest(BaseModel):
    idempotency_key: Optional[str] = Field(None, max_length=128)
    force_new: bool = Field(
        False,
        description="If false and a completed analysis already exists for this study, return it instead of duplicating.",
    )


class AnalysisResponse(BaseModel):
    id: str
    study_id: str
    patient_id: Optional[str] = None
    clinic_id: Optional[str] = None
    requested_by_doctor_id: Optional[str] = None
    requested_by_doctor_name: Optional[str] = None
    status: str
    predicted_class: Optional[str] = None
    predicted_class_probability: Optional[float] = None
    probabilities: Dict[str, float] = Field(default_factory=dict)
    raw_probabilities: Dict[str, float] = Field(default_factory=dict)
    binary_predictions: Dict[str, bool] = Field(default_factory=dict)
    model_name: str
    model_version: str
    temperature: Optional[float] = None
    decision_threshold: Optional[float] = None
    model_configuration: Dict[str, Any] = Field(default_factory=dict)
    latency_ms: Optional[float] = None
    has_explanation: bool = False
    error_message: Optional[str] = None
    reused_existing: bool = False
    created_at_utc: str
    completed_at_utc: Optional[str] = None


class AnalysisExplanationResponse(BaseModel):
    id: str
    analysis_id: str
    study_id: str
    target_class: str
    heatmap: List[float]
    peak_activation_time_s: float
    peak_sample_index: Optional[int] = None
    window_evaluated: List[int] = Field(default_factory=list)
    top_activating_leads: List[Dict[str, Any]] = Field(default_factory=list)
    lead_names: List[str] = Field(default_factory=list)
    num_samples: int
    sampling_rate_hz: int
    model_name: str
    model_version: str
    disclaimer: str
    created_at_utc: str


# --- Phase 5B: Doctor Review & Medical Report Lifecycle Schemas ---


class MedicalReportCreateRequest(BaseModel):
    report_scope: str = Field("full_explainable", description="summary or full_explainable")
    clinical_interpretation: Optional[str] = Field(None, max_length=8000)
    recommendations: Optional[str] = Field(None, max_length=4000)
    doctor_notes: Optional[str] = Field(None, max_length=4000)
    explanation_id: Optional[str] = Field(None, max_length=64)


class MedicalReportUpdateRequest(BaseModel):
    expected_version: int = Field(..., ge=1, description="Required optimistic concurrency version.")
    clinical_interpretation: Optional[str] = Field(None, max_length=8000)
    recommendations: Optional[str] = Field(None, max_length=4000)
    doctor_notes: Optional[str] = Field(None, max_length=4000)
    report_scope: Optional[str] = Field(None)
    target_status: Optional[str] = Field(None, description="Optional transition target (REVIEWED).")
    review_attestation: bool = Field(
        False, description="Explicit doctor attestation required when transitioning DRAFT -> REVIEWED."
    )


class MedicalReportFinalizeRequest(BaseModel):
    expected_version: int = Field(..., ge=1, description="Required optimistic concurrency version.")


class MedicalReportAIAnalysisSummary(BaseModel):
    analysis_id: str
    status: str
    predicted_class: Optional[str] = None
    predicted_class_probability: Optional[float] = None
    probabilities: Dict[str, float] = Field(default_factory=dict)
    model_name: str
    model_version: str
    temperature: Optional[float] = None
    has_explanation: bool = False
    explanation_id: Optional[str] = None
    explanation_target_class: Optional[str] = None
    peak_activation_time_s: Optional[float] = None
    top_activating_leads: List[Dict[str, Any]] = Field(default_factory=list)
    disclaimer: str
    completed_at_utc: Optional[str] = None


class MedicalReportResponse(BaseModel):
    id: str
    study_id: str
    patient_id: str
    clinic_id: str
    prediction_id: Optional[str] = None
    explanation_id: Optional[str] = None
    status: str
    report_scope: str
    version: int
    schema_version: str
    author_doctor_id: str
    author_doctor_name: Optional[str] = None
    clinical_interpretation: Optional[str] = None
    recommendations: Optional[str] = None
    doctor_notes: Optional[str] = None
    reviewed_by_doctor_id: Optional[str] = None
    reviewed_by_doctor_name: Optional[str] = None
    reviewed_at_utc: Optional[str] = None
    finalized_by_doctor_id: Optional[str] = None
    finalized_by_doctor_name: Optional[str] = None
    finalized_at_utc: Optional[str] = None
    has_pdf: bool = False
    pdf_checksum_sha256: Optional[str] = None
    pdf_generated_at_utc: Optional[str] = None
    ai_analysis_summary: Optional[MedicalReportAIAnalysisSummary] = None
    created_at_utc: str
    updated_at_utc: Optional[str] = None


# --- Phase 6B: Secure Doctor-to-Doctor Report Sharing Schemas ---


class ReportShareCreateRequest(BaseModel):
    recipient_email: Optional[str] = Field(None, min_length=3, max_length=254)
    recipient_doctor_id: Optional[str] = Field(None, min_length=1, max_length=64)
    share_note: Optional[str] = Field(None, max_length=1000)
    include_pdf: bool = True
    expires_in_hours: Optional[int] = Field(None, ge=1, le=720)
    expires_at_utc: Optional[str] = Field(None, max_length=64)
    idempotency_key: str = Field(..., min_length=8, max_length=128)


class ReportShareRevokeRequest(BaseModel):
    expected_version: int = Field(..., ge=1)


class ReportShareResponse(BaseModel):
    share_id: str
    medical_report_id: Optional[str] = None
    source_clinic_id: Optional[str] = None
    sender_doctor_id: str
    sender_name: Optional[str] = None
    sender_email: Optional[str] = None
    recipient_doctor_id: str
    recipient_name: Optional[str] = None
    recipient_email: Optional[str] = None
    report_version_snapshot: Optional[int] = None
    report_pdf_checksum_sha256: Optional[str] = None
    include_pdf: bool
    share_note: Optional[str] = None
    status: str
    version: int
    sent_at_utc: str
    expires_at_utc: Optional[str] = None
    acknowledged_at_utc: Optional[str] = None
    revoked_at_utc: Optional[str] = None
    revoked_by_doctor_id: Optional[str] = None
    last_accessed_at_utc: Optional[str] = None


class ReportShareOpenResponse(BaseModel):
    share: ReportShareResponse
    snapshot: Dict[str, Any]
    verification: Dict[str, Any]
