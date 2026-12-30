"""B enterprise chat bot and A enterprise calendar, sharing the Minutes CLI profile."""
import json
import os
import re
import ssl
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Thread

from auth_manager import CHECK_INTERVAL, check_once, status
from feishu import FeishuCLI

from .dialogue import BookingBot
from .enterprise import EnterpriseA, EnterpriseB, Settings

REQUIRED = {"calendar:calendar", "calendar:calendar:read", "contact:user:search", "offline_access"}


def _scopes(user: dict) -> set[str]:
    value = user.get("scope") or []
    return set(re.split(r"[\s,]+", value)) - {""} if isinstance(value, str) else set(value)


def _receive(data, submit) -> None:
    event = data.event
    message, sender = event.message, event.sender
    if message.message_type != "text" or sender.sender_type != "user":
        return
    text = (json.loads(message.content).get("text") or "").strip()
    text = re.sub(r"^(?:@_user_\d+\s*)+", "", text).strip()
    if text and sender.sender_id.open_id and message.chat_id and message.message_id:
        submit(message.chat_id, sender.sender_id.open_id, message.message_id, text)


def _keepalive(cli: FeishuCLI, stop: Event) -> None:
    while not stop.wait(CHECK_INTERVAL):
        try:
            check_once(cli)
        except Exception as error:
            print(f"预约服务的授权检查失败（{type(error).__name__}）", flush=True)


def run_bot(cli: FeishuCLI, settings: Settings) -> None:
    import certifi
    import lark_oapi as lark

    if not ssl.get_default_verify_paths().cafile:
        os.environ.setdefault("SSL_CERT_FILE", certifi.where())
    bot = BookingBot(EnterpriseA(cli, settings), EnterpriseB(settings))
    stop = Event()
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="meeting-booking") as worker:
        def receive(data):
            _receive(data, lambda *args: worker.submit(bot.handle, *args))

        handler = (lark.EventDispatcherHandler.builder("", "")
                   .register_p2_im_message_receive_v1(receive).build())
        client = lark.ws.Client(settings.app_b, settings.secret_b, event_handler=handler,
                                log_level=lark.LogLevel.ERROR, auto_reconnect=True)
        Thread(target=_keepalive, args=(cli, stop), daemon=True, name="booking-auth").start()
        print("正在启动 B 企业预约机器人，用户授权保活已开启。", flush=True)
        try:
            client.start()
        finally:
            stop.set()


def execute(action: str, query: str | None) -> int:
    cli = FeishuCLI()
    user = status(cli, os.environ.get("FEISHU_APP_ID", "").strip())
    scopes = _scopes(user)
    if action == "auth":
        if not scopes:
            print("当前没有已保存的用户权限。本次申请预约所需权限，妙记和表格权限需另外授权。")
        # Retain all existing Minutes and Base scopes when requesting Calendar access.
        cli.run("auth", "login", "--scope", " ".join(sorted(scopes | REQUIRED)))
        return 0
    if action == "run":
        if check_once(cli, force=True):
            raise ValueError("A 企业授权检查未通过，请先恢复妙记项目的 CLI 用户授权")
    if action in ("whoami", "status"):
        info = cli.run_json("api", "GET", "/open-apis/authen/v1/user_info", "--as", "user")
        print("A 企业日历用户", info.get("name") or info.get("open_id"))
        if action == "whoami":
            return 0
    if missing := REQUIRED - scopes:
        raise ValueError("预约缺少用户权限 " + ", ".join(sorted(missing)) + "。请运行 预约会议 auth")
    settings = Settings.load()
    if action == "status":
        print("A 企业预约授权范围已具备，B 企业机器人本地配置齐全。")
        print("Dify 已配置，未验证连通性。" if settings.dify_url and settings.dify_key else "Dify 未配置，请使用固定格式预约。")
        print("加入权限", settings.join_permission, "允许参与者发起", settings.allow_start)
    elif action == "search":
        print(json.dumps(EnterpriseA(cli, settings).search(query), ensure_ascii=False, indent=2))
    elif action == "run":
        run_bot(cli, settings)
    return 0
