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

# Security & Session Configuration
APP_ENV = os.environ.get("APP_ENV", "development").strip().lower()
AES_KEY_B64 = os.environ.get("AES_KEY_B64", None)
ACTIVE_KEK_VERSION = os.environ.get("ACTIVE_KEK_VERSION", "v1").strip() or "v1"
AES_KEYRING_JSON = os.environ.get("AES_KEYRING_JSON", "")
SQLITE_DB_PATH = os.environ.get(
    "SQLITE_DB_PATH",
    os.path.join(PROJECT_ROOT, "data", "ecg_sharing.db"),
)
DATABASE_URL = os.environ.get("DATABASE_URL", "")
SESSION_TTL_HOURS = float(os.environ.get("SESSION_TTL_HOURS", "12"))
SESSION_COOKIE_NAME = os.environ.get("SESSION_COOKIE_NAME", "ecg_session")
CSRF_COOKIE_NAME = os.environ.get("CSRF_COOKIE_NAME", "ecg_csrf")
CSRF_HEADER_NAME = "X-CSRF-Token"
CSRF_SECRET = os.environ.get("CSRF_SECRET", "")
TRUST_PROXY_HEADERS = os.environ.get("TRUST_PROXY_HEADERS", "false").strip().lower() == "true"
COOKIE_SAMESITE = os.environ.get("COOKIE_SAMESITE", "lax").strip().lower()
COOKIE_SECURE = (
    True
    if APP_ENV == "production"
    else os.environ.get("COOKIE_SECURE", "false").strip().lower() == "true"
)
AUTH_RATE_LIMIT_MAX = int(os.environ.get("AUTH_RATE_LIMIT_MAX", "10"))
AUTH_RATE_LIMIT_WINDOW_S = int(os.environ.get("AUTH_RATE_LIMIT_WINDOW_S", "60"))

# Private Storage Configuration (Phase 4A)
STORAGE_BACKEND = os.environ.get("STORAGE_BACKEND", "local").strip().lower()
PRIVATE_STORAGE_DIR = os.environ.get(
    "PRIVATE_STORAGE_DIR",
    os.path.join(PROJECT_ROOT, "data", "private_storage"),
)
MAX_ECG_UPLOAD_BYTES = int(os.environ.get("MAX_ECG_UPLOAD_BYTES", str(15 * 1024 * 1024)))
S3_BUCKET = os.environ.get("S3_BUCKET", "")
S3_ENDPOINT_URL = os.environ.get("S3_ENDPOINT_URL", "")
S3_REGION = os.environ.get("S3_REGION", "us-east-1")

# Server Configuration
API_HOST = os.environ.get("API_HOST", "127.0.0.1")
API_PORT = int(os.environ.get("API_PORT", "8000"))
_cors_env = os.environ.get("CORS_ORIGINS", "").strip()
_default_cors = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:5174",
    "http://127.0.0.1:5174",
    "http://localhost:3000",
]
CORS_ORIGINS = (
    [
        origin.strip()
        for origin in _cors_env.split(",")
        if origin.strip() and not (APP_ENV == "production" and origin.strip() == "*")
    ]
    if _cors_env
    else _default_cors
)
