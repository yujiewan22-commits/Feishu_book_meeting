import hashlib
import json
import logging
import multiprocessing
import os
from pathlib import Path
from queue import Empty
import ssl
from tempfile import TemporaryDirectory
from time import monotonic

from feishu import DATA_DIR, app_credentials


class ConnectionMessages(logging.Handler):
    """Report connection state without printing the SDK's WebSocket URL."""

    def __init__(self, messages):
        super().__init__()
        self.messages = messages

    def emit(self, record: logging.LogRecord) -> None:
        message = record.getMessage()
        if message.startswith("connected to "):
            self.messages.put(("ready", ""))
        elif message.startswith("receive message loop exit,"):
            self.messages.put(("error", "飞书长连接已断开"))


def save_event(event: dict) -> Path:
    directory = DATA_DIR / "events"
    directory.mkdir(parents=True, exist_ok=True)
    event_key = hashlib.sha256(event["event_id"].encode("utf-8")).hexdigest()
    destination = directory / f"{event_key}.json"
    with TemporaryDirectory(dir=directory, prefix=".event-") as staging:
        file = Path(staging) / "event.json"
        file.write_text(json.dumps(event, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        file.chmod(0o600)
        return file.replace(destination)


def receive_events(messages, topic: str | None = None) -> None:
    try:
        import certifi
        import lark_oapi as lark
    except ImportError:
        messages.put(("error", "飞书 SDK 不可用，请在项目解释器中安装 requirements.txt"))
        return

    ca_paths = ssl.get_default_verify_paths()
    if not ca_paths.cafile and not ca_paths.capath:
        os.environ.setdefault("SSL_CERT_FILE", certifi.where())

    logger = logging.getLogger("Lark")
    logger.handlers = [ConnectionMessages(messages)]
    logger.propagate = False

    def handle_event(data) -> None:
        header = data.header
        if not header or not header.event_id or not data.event or not data.event.meeting:
            raise ValueError("飞书会议事件缺少事件 ID 或会议内容")
        meeting = data.event.meeting
        if topic is not None and meeting.topic != topic:
            return
        event = {
            "type": header.event_type,
            "event_id": header.event_id,
            "create_time": header.create_time,
            "event": json.loads(lark.JSON.marshal(data.event)),
        }
        try:
            path = save_event(event)
        except OSError:
            messages.put(("error", "会议事件已收到，写入本地目录失败"))
            raise
        messages.put(("event", (header.event_id, header.event_type, meeting.meeting_source, str(path))))

    app_id, secret = app_credentials()
    if not app_id or not secret.strip():
        messages.put(("error", "请在 feishumeeting_tool/.env 中填写应用 ID 和 App Secret"))
        return
    handler = (
        lark.EventDispatcherHandler.builder("", "")
        .register_p2_vc_meeting_all_meeting_ended_v1(handle_event)
        .build()
    )
    try:
        lark.ws.Client(
            app_id, secret, event_handler=handler, log_level=lark.LogLevel.INFO,
            auto_reconnect=False,
        ).start()
    except Exception as error:
        code = getattr(error, "code", None)
        if isinstance(code, int):
            detail = str(error).replace(secret, "****")
            messages.put(("error", f"飞书长连接失败（{detail}）"))
        else:
            messages.put(("error", f"飞书长连接失败（{type(error).__name__}）"))


def listen_for_meetings(*, seconds: int, limit: int, topic: str | None = None) -> None:
    context = multiprocessing.get_context("spawn")
    messages = context.Queue()
    process = context.Process(target=receive_events, args=(messages, topic), daemon=True)
    print("正在建立飞书应用长连接。", flush=True)
    process.start()
    deadline = monotonic() + seconds
    received = set()
    connected = False
    try:
        while len(received) < limit:
            remaining = deadline - monotonic()
            if remaining <= 0:
                break
            try:
                kind, value = messages.get(timeout=min(remaining, 1))
            except Empty:
                if not process.is_alive():
                    raise ValueError("飞书长连接进程已退出")
                continue
            if kind == "ready":
                connected = True
                print("飞书应用长连接已建立，可以结束测试会议。", flush=True)
            elif kind == "error":
                raise ValueError(value)
            else:
                event_id, event_type, source, path = value
                if event_id not in received:
                    received.add(event_id)
                    print(f"已收到并保存 {event_type}，meeting_source={source}\n{path}", flush=True)

        if not received:
            result = "连接已建立，本轮未收到会议事件" if connected else "本轮未建立飞书长连接"
            raise ValueError(result)
    finally:
        if process.is_alive():
            process.terminate()
        process.join()
        messages.close()
