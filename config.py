import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

APP_ID = os.getenv("FEISHU_APP_ID", "").strip()
APP_SECRET = os.getenv("FEISHU_APP_SECRET", "").strip()
B_RELATED_USER_ID = os.getenv("B_RELATED_USER_ID", "").strip()

TIMEZONE = os.getenv("TIMEZONE", "Asia/Shanghai").strip()
OAUTH_SCOPES = os.getenv("OAUTH_SCOPES", "calendar:calendar").strip()
JOIN_MEETING_PERMISSION = os.getenv(
    "JOIN_MEETING_PERMISSION", "anyone_can_join"
).strip()

TOKEN_FILE = BASE_DIR / "data" / "user_token.json"

OPEN_BASE = "https://open.feishu.cn"
ACCOUNTS_BASE = "https://accounts.feishu.cn"


def validate_config(require_attendee: bool = False):
    missing = []
    if not APP_ID:
        missing.append("FEISHU_APP_ID")
    if not APP_SECRET:
        missing.append("FEISHU_APP_SECRET")
    if require_attendee and not B_RELATED_USER_ID:
        missing.append("B_RELATED_USER_ID")
    if missing:
        raise RuntimeError(
            "缺少配置：" + ", ".join(missing) + "。请复制 .env 为 .env 后填写。"
        )
