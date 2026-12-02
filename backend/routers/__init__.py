"""FastAPI router registry."""

from backend.routers import analyses, auth, clinics, patients, reports, research, sharing, studies, system

__all__ = ["analyses", "auth", "clinics", "patients", "reports", "research", "sharing", "studies", "system"]
