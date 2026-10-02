import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

APP_ID_A = os.getenv("APP_ID_A", "").strip()
APP_SECRET_A = os.getenv("APP_SECRET_A", "").strip()

APP_ID_B = os.getenv("APP_ID_B", "").strip()
APP_SECRET_B = os.getenv("APP_SECRET_B", "").strip()

B_TENANT_ID = os.getenv("B_TENANT_ID", "").strip()

TIMEZONE = os.getenv("TIMEZONE", "Asia/Shanghai").strip()
OAUTH_SCOPES = os.getenv(
    "OAUTH_SCOPES",
    "calendar:calendar calendar:calendar:read contact:user:search",
).strip()

JOIN_MEETING_PERMISSION = os.getenv(
    "JOIN_MEETING_PERMISSION",
    "only_event_attendees",
).strip()

ALLOW_ATTENDEES_START = os.getenv(
    "ALLOW_ATTENDEES_START",
    "true",
).strip().lower() in {"1", "true", "yes", "y", "on"}

TOKEN_FILE = BASE_DIR / "data" / "user_token.json"

OPEN_BASE = "https://open.feishu.cn"
ACCOUNTS_BASE = "https://accounts.feishu.cn"

DIFY_API_URL = os.getenv(
    "DIFY_API_URL",
    "http://localhost/v1/workflows/run",
).strip()


DIFY_API_KEY = os.getenv(
    "DIFY_API_KEY",
    "",
).strip()

def validate_a_config():
    missing = []
    if not APP_ID_A:
        missing.append("APP_ID_A")
    if not APP_SECRET_A:
        missing.append("APP_SECRET_A")
    if missing:
        raise RuntimeError("A 企业配置缺失：" + ", ".join(missing))


def validate_b_config():
    missing = []
    if not APP_ID_B:
        missing.append("APP_ID_B")
    if not APP_SECRET_B:
        missing.append("APP_SECRET_B")
    if missing:
        raise RuntimeError("B 企业配置缺失：" + ", ".join(missing))
