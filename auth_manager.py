"""Keep the meeting CLI's user session active without handling OAuth secrets."""

from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import datetime
import json
import os
import re
import sqlite3
import subprocess
import time
from uuid import uuid4

from feishu import DATA_DIR, FeishuCLI, FeishuRequestError

HOUR = 3600
DAY = 24 * HOUR
CHECK_INTERVAL = 30 * 60
PROBE_INTERVAL = 6 * HOUR
FAILURE_LIMIT = 3
CLI_ERRORS = (OSError, ValueError, subprocess.TimeoutExpired)
REASONS = {
    "login": "用户授权已失效或缺失。请在运行妙记服务的账号下重新完成飞书 CLI 用户授权。",
    "offline": "未检测到可用的刷新凭证。请检查 offline_access 和刷新设置，重新授权。",
    "warning": "刷新期限已不足一天或本轮授权已满 350 天。请检查续期状态，提前安排重新授权。",
    "unavailable": "连续多次无法验证用户授权。请检查服务器网络、CLI 凭证存储和服务日志。",
    "test": "这是授权提醒通道的测试消息，无需重新登录。",
}


@dataclass
class State:
    user: str = ""
    last_probe: int = 0
    failures: int = 0
    incident: str = ""
    delivery_key: str = ""
    sent_at: int = 0


class ProfileMismatch(ValueError):
    """Never send another app's operator a notification."""


def timestamp(value: object) -> int:
    if not value:
        return 0
    return int(datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp())


def status(cli: FeishuCLI, app_id: str) -> dict:
    result = cli.run_json("auth", "status", "--json", timeout=20)
    if result.get("appId") != app_id:
        raise ProfileMismatch("CLI 应用与会议组件配置不一致，请核对 .env 和 CLI 配置目录")
    identities = result.get("identities")
    if not isinstance(identities, dict):
        raise ValueError("无法识别 CLI 身份列表")
    user = identities.get("user") or {"status": "missing"}
    if not isinstance(user, dict):
        raise ValueError("无法识别 CLI 用户状态")
    return user


def logged_out(user: dict) -> bool:
    return any(user.get(k) in ("missing", "expired", "revoked", "unauthorized")
               for k in ("status", "tokenStatus"))


def inspect_user(cli: FeishuCLI, app_id: str, state: State, now: int, force: bool) -> tuple[str, str]:
    user = status(cli, app_id)
    identity = user.get("openId")
    if logged_out(user):
        if not state.user and isinstance(identity, str):
            state.user = identity
        return "login", "用户授权失效或缺失"
    if not isinstance(identity, str) or not identity.startswith("ou_"):
        raise ValueError("无法确定 CLI 用户")
    if state.user != identity:
        state.user, state.last_probe = identity, 0
        state.incident = ""
    access = timestamp(user.get("expiresAt"))
    refresh = timestamp(user.get("refreshExpiresAt"))
    due = (force or state.failures or state.incident or not state.last_probe
           or now - state.last_probe >= PROBE_INTERVAL or now < state.last_probe
           or user.get("tokenStatus") != "valid" or access <= now + 120 or refresh <= now + DAY)
    if due:
        # An authenticated read lets the CLI refresh under its own credential lock.
        try:
            info = cli.run_json("api", "GET", "/open-apis/authen/v1/user_info", "--as", "user", timeout=40)
        except CLI_ERRORS as error:
            if isinstance(error, FeishuRequestError) and error.code in ("20037", "20064", "20073"):
                return "login", "刷新凭证失效"
            if logged_out(status(cli, app_id)):
                return "login", "CLI 已无有效用户授权"
            raise
        user = status(cli, app_id)
        if info.get("open_id") != identity or user.get("openId") != identity:
            raise ValueError("保活前后用户身份不一致")
        access = timestamp(user.get("expiresAt"))
        refresh = timestamp(user.get("refreshExpiresAt"))
        if user.get("tokenStatus") != "valid" or access <= now:
            raise ValueError("未确认续期成功")
        state.last_probe = now
    if refresh <= now or refresh <= access:
        return "offline", "用户访问仍可用，但未确认可续期"
    granted = timestamp(user.get("grantedAt"))
    if refresh <= now + DAY or (granted and now - granted >= 350 * DAY):
        return "warning", "授权临近到期"
    action = "用户接口验证通过" if due else "本地授权有效"
    return "", f"{action}，访问有效至 {user['expiresAt']}，刷新有效至 {user['refreshExpiresAt']}"


def notify_bot(cli: FeishuCLI, target: str, state: State) -> None:
    if not re.fullmatch(r"ou_[a-zA-Z0-9_-]+", target):
        raise ValueError("未配置有效的提醒对象")
    message = f"【飞书妙记服务】{REASONS[state.incident]}"
    if state.incident != "test":
        message += "\n处理后在 Code 目录运行 .venv/bin/python feishumeeting_tool/main.py 授权保活 --force 验证。"
    reply = cli.run_json("im", "+messages-send", "--as", "bot", "--user-id", target,
                         "--text", message, "--idempotency-key", state.delivery_key,
                         "--format", "json", timeout=30)
    if not reply.get("message_id"):
        raise ValueError("未收到飞书消息 ID")


def send_test_notice() -> None:
    cli = FeishuCLI()
    try:
        user = status(cli, os.environ.get("FEISHU_APP_ID", "").strip())
        target = os.getenv("FEISHU_AUTH_ALERT_OPEN_ID", "").strip() or user.get("openId")
        if not target:
            raise ValueError("缺少接收人")
        notify_bot(cli, target, State(incident="test", delivery_key=str(uuid4())))
    except ProfileMismatch:
        raise
    except CLI_ERRORS as error:
        raise ValueError("测试通知发送失败，请核对机器人能力、应用发消息权限和接收人 open_id") from error
    print("机器人已发送一条授权提醒测试消息")


def check_once(cli: FeishuCLI, *, force: bool = False, notify: bool = True) -> int:
    app_id = os.getenv("FEISHU_APP_ID", "").strip()
    if not app_id:
        raise ValueError("请先配置 FEISHU_APP_ID")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = DATA_DIR / ".auth-health.sqlite3"
    with closing(sqlite3.connect(path, timeout=120)) as db, db:
        path.chmod(0o600)
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS health (app TEXT PRIMARY KEY, state TEXT NOT NULL)")
        row = db.execute("SELECT state FROM health WHERE app=?", (app_id,)).fetchone()
        state = State(**json.loads(row[0])) if row else State()
        now = int(time.time())
        try:
            reason, detail = inspect_user(cli, app_id, state, now, force)
            state.failures = 0
        except ProfileMismatch:
            raise
        except CLI_ERRORS as error:
            # Raw CLI output may contain user details. Only log the exception type.
            state.failures += 1
            detail = f"授权检查异常（{type(error).__name__}），连续 {state.failures} 次"
            reason = state.incident or ("unavailable" if state.failures >= FAILURE_LIMIT else "")
        print(datetime.fromtimestamp(now).isoformat(), detail, flush=True)
        if reason != state.incident:
            state.incident, state.sent_at, state.delivery_key = reason, 0, ""
        delivery_failed = False
        if reason and (not state.sent_at or now - state.sent_at >= DAY):
            if notify:
                if not state.delivery_key:
                    state.delivery_key = str(uuid4())
                recipient = os.getenv("FEISHU_AUTH_ALERT_OPEN_ID", "").strip() or state.user
                try:
                    notify_bot(cli, recipient, state)
                except CLI_ERRORS as error:
                    delivery_failed = True
                    kind = type(error).__name__
                    if isinstance(error, FeishuRequestError) and error.code.isdigit():
                        kind += f" {error.code}"
                    print(f"提醒未确认送达（{kind}），请检查接收人和机器人权限，下轮重试",
                          flush=True)
                else:
                    state.sent_at, state.delivery_key = now, ""
                    print("飞书机器人已发送提醒", flush=True)
            else:
                print("已禁用本次通知", flush=True)
        db.execute("INSERT OR REPLACE INTO health VALUES (?, ?)", (app_id, json.dumps(asdict(state))))
        return int(bool(state.failures or reason in ("login", "offline") or delivery_failed))


def run_keepalive(*, watch: bool, force: bool, notify: bool) -> int:
    cli = FeishuCLI()
    while True:
        try:
            result = check_once(cli, force=force, notify=notify)
        except sqlite3.Error as error:
            raise ValueError("无法读取或保存授权检查状态，请检查 data/feishu 目录权限和进程锁") from error
        if not watch:
            return result
        force = False
        time.sleep(CHECK_INTERVAL)
