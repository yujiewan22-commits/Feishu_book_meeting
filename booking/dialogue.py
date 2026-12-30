"""Multi-turn booking with the original Dify workflow's inputs and outputs."""
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

from .enterprise import EnterpriseA, EnterpriseB, Settings

FORMAT_HINT = "可按以下格式发送一条消息\n会议主题 | YYYY-MM-DD HH:MM | YYYY-MM-DD HH:MM"


@dataclass
class Draft:
    title: str = ""
    start_text: str = ""
    end_text: str = ""
    event_id: str = ""
    link: str = ""
    attendee: str = ""
    name: str = ""

    @property
    def step(self) -> str:
        if not self.title:
            return "title"
        if not self.start_text:
            return "start"
        return "ready" if self.end_text else "end"


def parse_message(settings: Settings, sender: str, text: str, draft: Draft) -> dict:
    parts = [part.strip() for part in text.replace("｜", "|").split("|")]
    if len(parts) == 3 and all(parts):
        return dict(zip(("title", "start_text", "end_text"), parts))
    if not settings.dify_url or not settings.dify_key:
        raise ValueError("未配置 Dify")
    inputs = {"user_input": text, "current_step": draft.step, "current_title": draft.title,
              "current_date": datetime.now(ZoneInfo(settings.timezone)).date().isoformat(),
              "current_start_text": draft.start_text, "current_end_text": draft.end_text}
    response = requests.post(settings.dify_url, headers={"Authorization": f"Bearer {settings.dify_key}"},
                             json={"inputs": inputs, "response_mode": "blocking", "user": sender}, timeout=30)
    response.raise_for_status()
    data = response.json()["data"]
    if data.get("status") != "succeeded" or not isinstance(data.get("outputs"), dict):
        raise ValueError("Dify 未返回预约字段")
    return {key: (data["outputs"].get(key) or "").strip() for key in ("title", "start_text", "end_text")}


class BookingBot:
    """The websocket queues messages for a single worker, so conversation turns stay ordered."""

    def __init__(self, calendar: EnterpriseA, robot: EnterpriseB):
        self.calendar = calendar
        self.robot = robot
        self.drafts: dict[tuple[str, str], Draft] = {}
        self.seen = OrderedDict()

    def handle(self, chat: str, sender: str, message_id: str, text: str) -> None:
        if message_id in self.seen:
            return
        self.seen[message_id] = None
        if len(self.seen) > 4096:
            self.seen.popitem(last=False)
        try:
            reply = self.process(chat, sender, message_id, text.strip())
            self.robot.send(chat, reply)
        except Exception as error:
            # Do not disclose raw HTTP responses, access credentials or contact information.
            print(f"预约消息处理异常（{type(error).__name__}）", flush=True)

    def process(self, chat: str, sender: str, message_id: str, text: str) -> str:
        key = (chat, sender)
        draft = self.drafts.get(key)
        if text in ("取消", "取消预约", "cancel"):
            self.drafts.pop(key, None)
            if draft and draft.event_id:
                return "已退出预约对话。已创建的日程仍保留，请在日历中管理。"
            return "已取消本次预约。"
        if draft and draft.event_id:
            if text != "重试邀请":
                return "日程已创建。请发送“重试邀请”补发邀请，或发送“取消”退出。"
            return self.finish(key, draft)
        if text in ("预约会议", "预约", "book"):
            self.drafts[key] = Draft()
            return "请输入会议主题、开始时间、结束时间或会议时长。\n" + FORMAT_HINT
        if draft is None:
            return "发送“预约会议”开始，发送“取消”退出本次对话。"

        try:
            parsed = parse_message(self.calendar.settings, sender, text, draft)
        except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
            return "暂时无法解析会议信息，已保留之前的填写内容。\n" + FORMAT_HINT
        for field, value in parsed.items():
            if value:
                setattr(draft, field, value)
        questions = {"title": "请告诉我会议主题。", "start": "请告诉我会议开始时间。",
                     "end": "请告诉我会议结束时间或时长。"}
        if draft.step in questions:
            return questions[draft.step]

        zone = ZoneInfo(self.calendar.settings.timezone)
        try:
            start = datetime.strptime(draft.start_text, "%Y-%m-%d %H:%M").replace(tzinfo=zone)
        except ValueError:
            draft.start_text = ""
            return "请重新输入开始时间，格式为 YYYY-MM-DD HH:MM。"
        try:
            end = datetime.strptime(draft.end_text, "%Y-%m-%d %H:%M").replace(tzinfo=zone)
        except ValueError:
            draft.end_text = ""
            return "请重新输入结束时间或时长。"
        if end <= start:
            draft.end_text = ""
            return "结束时间必须晚于开始时间，请重新输入结束时间或时长。"

        self.robot.send(chat, "正在识别预约人并创建会议，请稍候。")
        try:
            booker = self.robot.booker(sender)
            related = self.calendar.resolve(booker)
        except LookupError:
            return "无法唯一确定关联组织中的预约人，请联系管理员核对通讯录。"
        except Exception as error:
            print(f"查询预约人失败（{type(error).__name__}）", flush=True)
            return "暂时无法查询预约人，请联系管理员检查飞书授权。"
        draft.name = related["name"] or booker["name"]
        draft.attendee = related["open_id"]
        try:
            event = self.calendar.create(draft.title, start, end, draft.name, message_id)
            draft.event_id = event["event_id"]
            draft.link = event.get("app_link") or ""
        except Exception as error:
            print(f"创建日程未确认（{type(error).__name__}）", flush=True)
            self.drafts.pop(key, None)
            return "未能确认日程是否已创建，请先核对日历，避免重复预约。"
        return self.finish(key, draft)

    def finish(self, key: tuple[str, str], draft: Draft) -> str:
        try:
            self.calendar.invite(draft.event_id, draft.attendee)
        except Exception as error:
            print(f"添加参与人未确认（{type(error).__name__}）", flush=True)
            return "日程已创建，尚未确认邀请成功。请发送“重试邀请”，无需重新预约。"
        self.drafts.pop(key, None)
        return (f"会议预约成功\n主题　{draft.title}\n开始　{draft.start_text}\n结束　{draft.end_text}"
                f"\n参与人　{draft.name}\n日程链接　{draft.link}")
