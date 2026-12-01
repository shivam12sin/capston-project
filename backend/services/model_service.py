"""Shared ModelService instance for FastAPI routers."""

from backend.config import CHECKPOINT_PATH
from backend.model_service import ModelService

model_service = ModelService(checkpoint_path=CHECKPOINT_PATH)
