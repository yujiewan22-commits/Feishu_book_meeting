import argparse
import json
from datetime import datetime
from zoneinfo import ZoneInfo

import lark_oapi as lark
from lark_oapi.api.im.v1 import P2ImMessageReceiveV1

from auth.user_auth import UserAuth
from config import (
    APP_ID_B,
    APP_SECRET_B,
    TIMEZONE,
    validate_a_config,
    validate_b_config,
)
from services.booking_service import BookingService
from services.message_service import send_text_to_chat
from services.related_user_service import RelatedUserService
from state.state_manager import StateManager


state_manager = StateManager()
booking_service = BookingService()


def parse_local_time(text: str) -> datetime:
    dt = datetime.strptime(text.strip(), "%Y-%m-%d %H:%M")
    return dt.replace(tzinfo=ZoneInfo(TIMEZONE))


def handle_booking_message(
    *,
    chat_id: str,
    sender_open_id: str,
    text: str,
):
    text = text.strip()
    state = state_manager.get(sender_open_id)

    if text in {"取消", "取消预约", "cancel"}:
        state_manager.reset(sender_open_id)
        send_text_to_chat(chat_id, "已取消本次预约。")
        return

    if text in {"预约会议", "预约", "book"}:
        state_manager.start(sender_open_id)
        send_text_to_chat(chat_id, "请输入会议主题。")
        return

    if state.step == "idle":
        send_text_to_chat(
            chat_id,
            "发送“预约会议”开始预约；发送“取消”可随时退出。",
        )
        return

    if state.step == "title":
        if not text:
            send_text_to_chat(chat_id, "会议主题不能为空，请重新输入。")
            return

        state_manager.set_title(sender_open_id, text)
        send_text_to_chat(
            chat_id,
            "请输入开始时间，格式：YYYY-MM-DD HH:MM\n"
            "例如：2026-10-01 14:00",
        )
        return

    if state.step == "start":
        try:
            parse_local_time(text)
        except ValueError:
            send_text_to_chat(
                chat_id,
                "开始时间格式不正确，请使用：YYYY-MM-DD HH:MM",
            )
            return

        state_manager.set_start(sender_open_id, text)
        send_text_to_chat(
            chat_id,
            "请输入结束时间，格式：YYYY-MM-DD HH:MM",
        )
        return

    if state.step == "end":
        try:
            start_at = parse_local_time(state.start_text)
            end_at = parse_local_time(text)

            if end_at <= start_at:
                send_text_to_chat(
                    chat_id,
                    "结束时间必须晚于开始时间，请重新输入结束时间。",
                )
                return

        except ValueError:
            send_text_to_chat(
                chat_id,
                "结束时间格式不正确，请使用：YYYY-MM-DD HH:MM",
            )
            return

        send_text_to_chat(chat_id, "正在识别身份并创建会议，请稍候……")

        try:
            result = booking_service.create_booking(
                booker_open_id=sender_open_id,
                title=state.title,
                start_at=start_at,
                end_at=end_at,
            )

            event = result["event"]
            related_user = result["related_user"]

            send_text_to_chat(
                chat_id,
                "✅ 会议预约成功\n"
                f"主题：{state.title}\n"
                f"开始：{state.start_text}\n"
                f"结束：{text}\n"
                f"参与人：{related_user['name']}\n"
                f"日程链接：{event.get('app_link', '')}",
            )
            state_manager.reset(sender_open_id)

        except Exception as e:
            state_manager.reset(sender_open_id)
            send_text_to_chat(
                chat_id,
                "❌ 会议预约失败\n"
                f"{e}\n\n"
                "本次状态已重置，请发送“预约会议”重新开始。",
            )
        return


def on_message(data: P2ImMessageReceiveV1) -> None:
    try:
        event = data.event
        message = event.message
        sender = event.sender

        if getattr(message, "message_type", "") != "text":
            return

        sender_open_id = sender.sender_id.open_id
        chat_id = message.chat_id
        text = (json.loads(message.content).get("text") or "").strip()

        if not sender_open_id or not chat_id:
            return

        handle_booking_message(
            chat_id=chat_id,
            sender_open_id=sender_open_id,
            text=text,
        )

    except Exception as e:
        print(f"[MessageHandler] error: {e}")


def run_bot():
    validate_a_config()
    validate_b_config()

    user = UserAuth().get_user_info()
    print(f"[A User] {user.get('name')} {user.get('open_id')}")

    handler = (
        lark.EventDispatcherHandler.builder("", "")
        .register_p2_im_message_receive_v1(on_message)
        .build()
    )

    ws_client = lark.ws.Client(
        APP_ID_B,
        APP_SECRET_B,
        event_handler=handler,
        log_level=lark.LogLevel.INFO,
    )

    print("[Bot] B 企业机器人长连接启动。")
    ws_client.start()


def cmd_auth(_args):
    UserAuth().login()


def cmd_whoami(_args):
    print(
        json.dumps(
            UserAuth().get_user_info(),
            ensure_ascii=False,
            indent=2,
        )
    )


def cmd_search(args):
    print(
        json.dumps(
            RelatedUserService().search(args.query),
            ensure_ascii=False,
            indent=2,
        )
    )


def cmd_logout(_args):
    UserAuth().logout_local()


def build_parser():
    parser = argparse.ArgumentParser(
        description="B 企业机器人交互 + A 企业用户身份创建跨组织会议"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("auth")
    p.set_defaults(func=cmd_auth)

    p = sub.add_parser("whoami")
    p.set_defaults(func=cmd_whoami)

    p = sub.add_parser("search")
    p.add_argument("query")
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("logout-local")
    p.set_defaults(func=cmd_logout)

    p = sub.add_parser("run")
    p.set_defaults(func=lambda _args: run_bot())

    return parser


if __name__ == "__main__":
    args = build_parser().parse_args()
    args.func(args)
