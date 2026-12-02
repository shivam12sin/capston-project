"""FastAPI router registry."""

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

__all__ = [
    "analyses",
    "auth",
    "clinics",
    "medical_reports",
    "patients",
    "report_shares",
    "reports",
    "research",
    "sharing",
    "studies",
    "system",
]
