import os
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:          
    sys.path.insert(0, str(ROOT))

load_dotenv(ROOT / "config.env")


def _path(name: str, default: str) -> Path:
    p = Path(os.getenv(name) or default)
    return p if p.is_absolute() else ROOT / p


DATA_DIR = _path("DATA_DIR", "data")
INPUT_DIR = _path("INPUT_DIR", "data/input")
REFERENCE_DIR = _path("REFERENCE_DIR", "data/reference")
SOURCE_FILE = _path("SOURCE_FILE", "data/input/online_retail_II.csv")
RAW_OUTPUT_FILE = _path("RAW_OUTPUT_FILE", "data/raw")

LOG_DIR = _path("LOG_DIR", "log")
LOG_FILE = LOG_DIR / f"pipeline_log_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"

API_HOST = os.getenv("API_HOST", "127.0.0.1")
API_PORT = int(os.getenv("API_PORT", "8000"))