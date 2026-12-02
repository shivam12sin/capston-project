"""FastAPI router registry."""

from backend.routers import auth, clinics, patients, reports, research, sharing, system

__all__ = ["auth", "clinics", "patients", "reports", "research", "sharing", "system"]
