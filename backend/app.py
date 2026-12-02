"""
FastAPI Backend Application for End-to-End ECG Deep Learning Analysis.

Features:
- 12-lead ECG inference with calibrated probabilities
- Class-specific temporal Grad-CAM explanations
- AES-256-GCM authenticated report encryption and tamper detection
- Multi-doctor authentication and encrypted report sharing
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.config import CORS_ORIGINS
from backend.routers import (
    analyses,
    auth,
    clinics,
    medical_reports,
    patients,
    report_shares,
    reports,
    research,
    sharing,
    studies,
    system,
)
from backend.services.model_service import model_service  # noqa: F401

app = FastAPI(
    title="ECG Capstone Deep Learning API",
    description="End-to-end 12-lead ECG analysis prototype with calibrated multi-label prediction, Grad-CAM attribution, and AES-256-GCM secure reports.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(system.router)
app.include_router(research.router)
app.include_router(reports.router)
app.include_router(auth.router)
app.include_router(clinics.router)
app.include_router(patients.router)
app.include_router(studies.router)
app.include_router(analyses.router)
app.include_router(medical_reports.router)
app.include_router(report_shares.router)
app.include_router(sharing.router)
