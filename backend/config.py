"""
Backend Configuration for ECG Capstone API.
"""

import os
from typing import List
from dotenv import load_dotenv

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(PROJECT_ROOT, ".env"))

# Model and Checkpoint Configuration
CHECKPOINT_PATH = os.environ.get(
    "CHECKPOINT_PATH",
    os.path.join(PROJECT_ROOT, "checkpoints", "baseline_1dcnn_best.pt")
)
MODEL_NAME = "Baseline 1D CNN"
TEMPERATURE = float(os.environ.get("CALIBRATION_TEMPERATURE", "1.113"))
DECISION_THRESHOLD = float(os.environ.get("DECISION_THRESHOLD", "0.5"))

# Signal Specifications
TARGET_LABELS: List[str] = ["NORM", "MI", "STTC", "CD", "HYP"]
LEAD_NAMES: List[str] = ["I", "II", "III", "aVR", "aVL", "aVF", "V1", "V2", "V3", "V4", "V5", "V6"]
NUM_LEADS = 12
SAMPLING_RATE_HZ = 100
EXPECTED_SIGNAL_LENGTH = 1000  # 10.0 seconds at 100 Hz

# Security Configuration
AES_KEY_B64 = os.environ.get("AES_KEY_B64", None)
SQLITE_DB_PATH = os.environ.get(
    "SQLITE_DB_PATH",
    os.path.join(PROJECT_ROOT, "data", "ecg_sharing.db"),
)
DATABASE_URL = os.environ.get("DATABASE_URL", "")
SESSION_TTL_HOURS = float(os.environ.get("SESSION_TTL_HOURS", "12"))

# Server Configuration
API_HOST = os.environ.get("API_HOST", "127.0.0.1")
API_PORT = int(os.environ.get("API_PORT", "8000"))
_cors_env = os.environ.get("CORS_ORIGINS", "").strip()
CORS_ORIGINS = (
    [origin.strip() for origin in _cors_env.split(",") if origin.strip()]
    if _cors_env
    else [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "*",
    ]
)
