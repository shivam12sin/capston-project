"""System and Demo Record routes."""

import os
from typing import List

from fastapi import APIRouter

from backend.config import (
    CHECKPOINT_PATH,
    DECISION_THRESHOLD,
    EXPECTED_SIGNAL_LENGTH,
    LEAD_NAMES,
    MODEL_NAME,
    SAMPLING_RATE_HZ,
    TARGET_LABELS,
    TEMPERATURE,
)
from backend.schemas import DemoRecord, HealthResponse, MetadataResponse
from backend.services.model_service import model_service

router = APIRouter()


@router.get("/health", response_model=HealthResponse, tags=["System"])
def get_health():
    """Service health and model load state (never leaks secrets)."""
    return HealthResponse(
        status="ok",
        model_loaded=model_service.model_loaded,
        model_name=MODEL_NAME,
        device=str(model_service.device),
        checkpoint_path=os.path.basename(CHECKPOINT_PATH),
    )


@router.get("/metadata", response_model=MetadataResponse, tags=["System"])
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


@router.get("/records/demo", response_model=List[DemoRecord], tags=["Demo"])
def get_demo_records():
    """Retrieve pre-extracted PTB-XL validation records (clearly labelled demo data)."""
    return model_service.get_demo_records()
