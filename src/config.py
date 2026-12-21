import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

DATABASE_URL = os.environ.get("DATABASE_URL")   # from .env locally, or the environment in Docker/CI
DATA_RAW = ROOT / "data" / "raw"
DATA_PROCESSED = ROOT / "data" / "processed"
REGION = "VIC1"   # AEMO's region code for Victoria
ALERT_MAE_MW = 290.0
MODELS_DIR = ROOT / "models"

# The two final configurations chosen in Phase 4 (see README results)
FINAL_MODELS = {
    "independent": {"train_weather": "hybrid"},
    "correction": {"train_weather": "hybrid", "aemo": "residual", "train_start": "2024-01-02"},
}