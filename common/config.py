import os
from pathlib import Path

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql+asyncpg://factory:factory@localhost/factory")
REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
OUTPUT_DIR = Path(os.environ.get("OUTPUT_DIR", "./data/outputs"))
MODELS_YAML = Path(os.environ.get("MODELS_YAML", "./models.yaml"))

SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret")
ADMIN_API_KEY = os.environ.get("ADMIN_API_KEY", "")
DEFAULT_DAILY_JOBS = int(os.environ.get("DEFAULT_DAILY_JOBS", "100"))
DEFAULT_DAILY_GPU_SECONDS = int(os.environ.get("DEFAULT_DAILY_GPU_SECONDS", "14400"))

TERMINAL_STATES = {"succeeded", "failed", "cancelled"}


def job_channel(job_id: str) -> str:
    return f"job:{job_id}"


def cancel_key(job_id: str) -> str:
    return f"cancel:{job_id}"
