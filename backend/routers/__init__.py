"""FastAPI router registry."""

from backend.routers import auth, reports, research, sharing, system

__all__ = ["auth", "reports", "research", "sharing", "system"]
