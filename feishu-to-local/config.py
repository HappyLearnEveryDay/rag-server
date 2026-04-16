import os
from dotenv import load_dotenv

load_dotenv()


def _require(key: str) -> str:
    value = os.getenv(key)
    if not value:
        raise EnvironmentError(f"Missing required environment variable: {key}")
    return value


APP_ID = _require("FEISHU_APP_ID")
APP_SECRET = _require("FEISHU_APP_SECRET")

EXPORT_FORMAT = os.getenv("EXPORT_FORMAT", "docx").lower()
SYNC_INTERVAL_MINUTES = int(os.getenv("SYNC_INTERVAL_MINUTES", "60"))
OUTPUT_DIR = os.path.abspath(os.getenv("OUTPUT_DIR", "./output"))
