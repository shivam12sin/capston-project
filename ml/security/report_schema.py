"""
Structured Report Schema for Explainable ECG Analysis.

Defines schemas for:
- Summary reports (predictions + calibrated probabilities + model metadata)
- Full explainable reports (summary + 1,000-point Grad-CAM heatmap + top activating leads)
- Authenticated Additional Data (AAD) generation and semantic cross-validation
"""

import uuid
import math
from datetime import datetime, timezone
from typing import Dict, List, Optional, Any
from pydantic import BaseModel, Field, field_validator, model_validator

# Fixed canonical target classes for PTB-XL multi-label classification
TARGET_LABELS: List[str] = ["NORM", "MI", "STTC", "CD", "HYP"]
CURRENT_SCHEMA_VERSION: str = "2.0.0"
DEFAULT_DISCLAIMER: str = (
    "Research and educational prototype only. Not for clinical diagnostic use or patient care decisions."
)


class ModelMetadata(BaseModel):
    model_name: str = Field(..., description="Architecture name")
    checkpoint_id: str = Field(..., description="Checkpoint filename or version identifier")
    calibrated: bool = Field(True, description="Whether temperature scaling was applied")
    temperature: float = Field(..., gt=0.0, description="Calibration temperature parameter")
    decision_threshold: float = Field(0.5, ge=0.0, le=1.0, description="Operating binary classification threshold")
    target_labels: List[str] = Field(default_factory=lambda: list(TARGET_LABELS))

    @field_validator("target_labels")
    @classmethod
    def validate_labels_order(cls, v: List[str]) -> List[str]:
        if v != TARGET_LABELS:
            raise ValueError(f"target_labels must match canonical order {TARGET_LABELS}, got {v}")
        return v


class LeadEnergy(BaseModel):
    lead: str = Field(..., description="ECG lead identifier, e.g. 'I', 'V2'")
    energy_score: float = Field(..., ge=0.0, description="Lead activation energy score")


class ExplanationPayload(BaseModel):
    target_class: str = Field(..., description="Target diagnostic class explained by Grad-CAM")
    heatmap: List[float] = Field(..., description="1,000-point temporal activation heatmap in [0.0, 1.0]")
    peak_activation_time_s: float = Field(..., ge=0.0, le=10.0, description="Timestamp of peak activation in seconds")
    top_activating_leads: List[LeadEnergy] = Field(
        default_factory=list, description="Ranked list of leads contributing highest activation energy"
    )

    @field_validator("target_class")
    @classmethod
    def validate_target_class(cls, v: str) -> str:
        if v not in TARGET_LABELS:
            raise ValueError(f"target_class must be one of {TARGET_LABELS}, got '{v}'")
        return v

    @field_validator("heatmap")
    @classmethod
    def validate_heatmap_values(cls, v: List[float]) -> List[float]:
        if len(v) != 1000:
            raise ValueError(f"heatmap must contain exactly 1,000 points, got {len(v)}")
        for i, val in enumerate(v):
            if math.isnan(val) or math.isinf(val):
                raise ValueError(f"heatmap contains NaN or Inf at index {i}")
            if val < 0.0 or val > 1.0:
                raise ValueError(f"heatmap values must be in [0.0, 1.0], index {i} has value {val}")
        return v


class ExplainableECGReport(BaseModel):
    schema_version: str = Field(CURRENT_SCHEMA_VERSION, description="Report schema version")
    report_id: str = Field(..., description="Unique message/report UUID")
    record_id: str = Field(..., description="De-identified ECG record identifier (e.g. PTB-XL-VAL-08)")
    timestamp_utc: str = Field(..., description="ISO 8601 UTC creation timestamp")
    probabilities: Dict[str, float] = Field(..., description="Predicted class probabilities in canonical order")
    predictions: Dict[str, bool] = Field(..., description="Binary thresholded predictions in canonical order")
    model_metadata: ModelMetadata = Field(..., description="Model and calibration parameters")
    explanation: Optional[ExplanationPayload] = Field(
        None, description="Grad-CAM explanation payload (optional for summary reports)"
    )
    disclaimer: str = Field(DEFAULT_DISCLAIMER, description="Clinical use disclaimer")

    @field_validator("probabilities")
    @classmethod
    def validate_probabilities(cls, v: Dict[str, float]) -> Dict[str, float]:
        if set(v.keys()) != set(TARGET_LABELS):
            raise ValueError(f"probabilities keys must contain {TARGET_LABELS}, got {list(v.keys())}")
        for k, p in v.items():
            if math.isnan(p) or math.isinf(p) or p < 0.0 or p > 1.0:
                raise ValueError(f"probability for {k} must be in [0.0, 1.0], got {p}")
        return {k: float(v[k]) for k in TARGET_LABELS}

    @field_validator("predictions")
    @classmethod
    def validate_predictions(cls, v: Dict[str, bool]) -> Dict[str, bool]:
        if set(v.keys()) != set(TARGET_LABELS):
            raise ValueError(f"predictions keys must contain {TARGET_LABELS}, got {list(v.keys())}")
        return {k: bool(v[k]) for k in TARGET_LABELS}


def build_report(
    record_id: str,
    probabilities: Dict[str, float],
    predictions: Dict[str, bool],
    model_name: str = "Baseline 1D CNN",
    checkpoint_id: str = "baseline_1dcnn_best.pt",
    calibrated: bool = True,
    temperature: float = 1.113,
    decision_threshold: float = 0.5,
    explanation_target_class: Optional[str] = None,
    heatmap: Optional[List[float]] = None,
    peak_activation_time_s: Optional[float] = None,
    top_activating_leads: Optional[List[Dict[str, Any]]] = None,
    report_id: Optional[str] = None,
    timestamp_utc: Optional[str] = None,
    schema_version: str = CURRENT_SCHEMA_VERSION,
) -> ExplainableECGReport:
    """
    Construct and validate a structured ExplainableECGReport instance.
    """
    rep_id = report_id or str(uuid.uuid4())
    ts = timestamp_utc or datetime.now(timezone.utc).isoformat()

    explanation_obj = None
    if explanation_target_class is not None and heatmap is not None:
        leads_objs = [
            LeadEnergy(lead=item["lead"], energy_score=float(item["energy_score"]))
            for item in (top_activating_leads or [])
        ]
        explanation_obj = ExplanationPayload(
            target_class=explanation_target_class,
            heatmap=heatmap,
            peak_activation_time_s=peak_activation_time_s if peak_activation_time_s is not None else 0.0,
            top_activating_leads=leads_objs,
        )

    meta = ModelMetadata(
        model_name=model_name,
        checkpoint_id=checkpoint_id,
        calibrated=calibrated,
        temperature=temperature,
        decision_threshold=decision_threshold,
    )

    return ExplainableECGReport(
        schema_version=schema_version,
        report_id=rep_id,
        record_id=str(record_id),
        timestamp_utc=ts,
        probabilities={k: float(probabilities[k]) for k in TARGET_LABELS},
        predictions={k: bool(predictions[k]) for k in TARGET_LABELS},
        model_metadata=meta,
        explanation=explanation_obj,
        disclaimer=DEFAULT_DISCLAIMER,
    )


def generate_report_aad(
    report_dict: Dict[str, Any],
    sender_doctor_id: Optional[str] = None,
    recipient_doctor_id: Optional[str] = None,
) -> Dict[str, str]:
    """
    Generate canonical Authenticated Additional Data (AAD) dictionary binding
    the public metadata of the envelope to the report content.
    """
    explanation = report_dict.get("explanation")
    target_class = "NONE"
    if explanation and isinstance(explanation, dict):
        target_class = explanation.get("target_class", "NONE")

    aad = {
        "schema_version": str(report_dict.get("schema_version", CURRENT_SCHEMA_VERSION)),
        "report_id": str(report_dict.get("report_id", "")),
        "record_id": str(report_dict.get("record_id", "")),
        "target_class": str(target_class),
        "timestamp_utc": str(report_dict.get("timestamp_utc", "")),
    }
    if sender_doctor_id is not None:
        aad["sender_doctor_id"] = str(sender_doctor_id)
    if recipient_doctor_id is not None:
        aad["recipient_doctor_id"] = str(recipient_doctor_id)
    return aad


def validate_semantic_consistency(
    report_dict: Dict[str, Any],
    aad_dict: Dict[str, Any],
    expected_sender_id: Optional[str] = None,
    expected_recipient_id: Optional[str] = None,
) -> None:
    """
    Perform semantic cross-validation between the authenticated AAD metadata
    and the decrypted report payload.
    
    Raises ValueError on any semantic mismatch.
    """
    if not isinstance(report_dict, dict):
        raise ValueError("Decrypted report must be a JSON dictionary.")

    # 1. Schema version agreement
    if str(report_dict.get("schema_version")) != str(aad_dict.get("schema_version")):
        raise ValueError(
            f"Semantic mismatch: AAD schema_version '{aad_dict.get('schema_version')}' "
            f"does not match report schema_version '{report_dict.get('schema_version')}'"
        )

    # 2. Report ID agreement
    if str(report_dict.get("report_id")) != str(aad_dict.get("report_id")):
        raise ValueError(
            f"Semantic mismatch: AAD report_id '{aad_dict.get('report_id')}' "
            f"does not match report report_id '{report_dict.get('report_id')}'"
        )

    # 3. Record ID agreement
    if str(report_dict.get("record_id")) != str(aad_dict.get("record_id")):
        raise ValueError(
            f"Semantic mismatch: AAD record_id '{aad_dict.get('record_id')}' "
            f"does not match report record_id '{report_dict.get('record_id')}'"
        )

    # 4. Explanation target class agreement
    explanation = report_dict.get("explanation")
    report_target = "NONE"
    if explanation and isinstance(explanation, dict):
        report_target = explanation.get("target_class", "NONE")

    aad_target = str(aad_dict.get("target_class", "NONE"))
    if report_target != aad_target:
        raise ValueError(
            f"Semantic mismatch: AAD target_class '{aad_target}' "
            f"does not match report explanation target_class '{report_target}'"
        )

    # 5. Timestamp agreement
    if str(report_dict.get("timestamp_utc")) != str(aad_dict.get("timestamp_utc")):
        raise ValueError(
            f"Semantic mismatch: AAD timestamp_utc '{aad_dict.get('timestamp_utc')}' "
            f"does not match report timestamp_utc '{report_dict.get('timestamp_utc')}'"
        )

    # 6. Optional sender/recipient AAD binding for multi-doctor sharing
    if expected_sender_id is not None:
        if str(aad_dict.get("sender_doctor_id")) != str(expected_sender_id):
            raise ValueError(
                f"Semantic mismatch: AAD sender_doctor_id '{aad_dict.get('sender_doctor_id')}' "
                f"does not match expected sender '{expected_sender_id}'"
            )

    if expected_recipient_id is not None:
        if str(aad_dict.get("recipient_doctor_id")) != str(expected_recipient_id):
            raise ValueError(
                f"Semantic mismatch: AAD recipient_doctor_id '{aad_dict.get('recipient_doctor_id')}' "
                f"does not match expected recipient '{expected_recipient_id}'"
            )
