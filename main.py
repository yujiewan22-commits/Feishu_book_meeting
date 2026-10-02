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
from services.dify_service import (
    DifyService
)
from services.booking_service import BookingService
from services.message_service import send_text_to_chat
from services.related_user_service import RelatedUserService
from state.state_manager import StateManager


state_manager = StateManager()
booking_service = BookingService()
dify_service = DifyService()

def parse_local_time(text: str) -> datetime:
    dt = datetime.strptime(text.strip(), "%Y-%m-%d %H:%M")
    return dt.replace(tzinfo=ZoneInfo(TIMEZONE))


def handle_booking_message(
    *,
    chat_id: str,
    sender_open_id: str,
    text: str,
):
    """
    B 企业机器人会议预约核心流程。

    新流程：

    用户消息
        ↓
    Dify 提取本轮会议字段
        ↓
    合并到 BookingState
        ↓
    StateManager 判断还缺什么
        ↓
    缺字段：继续询问
        ↓
    ready：正式创建会议
    """

    text = (
        text.strip()
    )

    # ========================================================
    # 空消息
    # ========================================================

    if not text:

        return


    state = (
        state_manager
        .get(
            sender_open_id
        )
    )


    # ========================================================
    # 取消预约
    # ========================================================

    if text in {
        "取消",
        "取消预约",
        "cancel",
    }:

        state_manager.reset(
            sender_open_id
        )

        send_text_to_chat(
            chat_id,
            "已取消本次预约。",
        )

        return


    # ========================================================
    # 启动预约流程
    #
    # 固定控制命令由 Python 直接处理，
    # 不需要调用 Dify。
    # ========================================================

    if text in {
        "预约会议",
        "预约",
        "book",
    }:

        state_manager.start(
            sender_open_id
        )

        send_text_to_chat(
            chat_id,
            "请输入会议主题、开始时间、结束时间等信息。",
        )

        return


    # ========================================================
    # idle
    #
    # 当前仍保持原有业务规则：
    # 必须先发送“预约会议”进入预约流程。
    # ========================================================

    if (
        state.step
        == "idle"
    ):

        send_text_to_chat(
            chat_id,
            "发送“预约会议”开始预约；"
            "发送“取消”可随时退出。",
        )

        return


    # ========================================================
    # 调用 Dify
    #
    # 无论当前缺 title / start / end，
    # 都让 Dify 理解用户当前这一轮自然语言。
    # ========================================================

    try:

        parsed = (
            dify_service
            .parse_booking_message(
                text=text,
                current_state=state,
                user_id=sender_open_id,
            )
        )

    except Exception as e:

        # Dify 调用失败不清空状态。
        #
        # 已经收集的 title / start / end
        # 仍然保留，用户可以稍后继续。
        print(
            "[Dify] "
            f"解析失败：{e}"
        )

        send_text_to_chat(
            chat_id,
            "暂时无法理解这条会议信息，并联系开发者"
            "请稍后重新发送。",
        )

        return


    print(
        "[Dify] "
        f"parsed={parsed}"
    )


    # ========================================================
    # 合并 Dify 本轮解析结果
    # ========================================================

    state = (
        state_manager
        .merge_parsed(
            sender_open_id,
            parsed,
        )
    )


    print(
        "[State] "
        f"{state}"
    )


    # ========================================================
    # title
    #
    # 当前还缺会议主题。
    # ========================================================

    if (
        state.step
        == "title"
    ):

        send_text_to_chat(
            chat_id,
            "请告诉我会议主题。",
        )

        return


    # ========================================================
    # start
    #
    # 当前还缺会议开始时间。
    # ========================================================

    if (
        state.step
        == "start"
    ):

        send_text_to_chat(
            chat_id,
            "请告诉我会议开始时间。",
        )

        return


    # ========================================================
    # end
    #
    # 当前还缺会议结束时间。
    #
    # 用户既可以说：
    # - 晚上九点
    # - 21:00
    # - 一个小时
    #
    # 由 Dify 根据 current_step / current_start_text 理解。
    # ========================================================

    if (
        state.step
        == "end"
    ):

        send_text_to_chat(
            chat_id,
            "请告诉我会议结束时间"
            "或会议时长。",
        )

        return


    # ========================================================
    # ready
    #
    # title / start_text / end_text 均已完整。
    # ========================================================

    if (
        state.step
        != "ready"
    ):

        return


    # ========================================================
    # 最终时间格式校验
    #
    # Dify 负责理解自然语言，
    # Python 仍然负责验证业务输入是否合法。
    # ========================================================

    try:

        start_at = (
            parse_local_time(
                state.start_text
            )
        )

    except ValueError:

        # 开始时间解析异常，dify输出为空
        # 只清空 start，不清空整次预约。
        state.start_text = ""

        state_manager.refresh_step(
            sender_open_id
        )

        send_text_to_chat(
            chat_id,
            "开始时间解析失败，"
            "请重新告诉我会议开始时间。",
        )

        return


    try:

        end_at = (
            parse_local_time(
                state.end_text
            )
        )

    except ValueError:

        # 结束时间解析异常，
        # 只重新收集结束时间。
        state.end_text = ""

        state_manager.refresh_step(
            sender_open_id
        )

        send_text_to_chat(
            chat_id,
            "结束时间解析失败，"
            "请重新告诉我会议结束时间"
            "或会议时长。",
        )

        return


    # ========================================================
    # 时间先后关系检查
    # ========================================================

    if (
        end_at
        <= start_at
    ):

        # 只重新要求结束时间，
        # 已经确认的主题和开始时间保留。
        state.end_text = ""

        state_manager.refresh_step(
            sender_open_id
        )

        send_text_to_chat(
            chat_id,
            "结束时间必须晚于开始时间，"
            "请重新告诉我会议结束时间"
            "或会议时长。",
        )

        return


    # ========================================================
    # 正式进入会议创建
    # ========================================================

    send_text_to_chat(
        chat_id,
        "正在识别身份并创建会议，"
        "请稍候……",
    )


    try:

        result = (
            booking_service
            .create_booking(
                booker_open_id=
                    sender_open_id,

                title=
                    state.title,

                start_at=
                    start_at,

                end_at=
                    end_at,
            )
        )


        event = (
            result[
                "event"
            ]
        )


        related_user = (
            result[
                "related_user"
            ]
        )


        # ====================================================
        # 预约成功
        # ====================================================

        send_text_to_chat(
            chat_id,

            "✅ 会议预约成功\n"

            f"主题："
            f"{state.title}\n"

            f"开始："
            f"{state.start_text}\n"

            f"结束："
            f"{state.end_text}\n"

            f"参与人："
            f"{related_user['name']}\n"

            f"日程链接："
            f"{event.get('app_link', '')}",
        )


        state_manager.reset(
            sender_open_id
        )


    except Exception as e:

        state_manager.reset(
            sender_open_id
        )

        send_text_to_chat(
            chat_id,

            "❌ 会议预约失败\n"

            f"{e}\n\n"

            "本次状态已重置，"
            "请发送“预约会议”重新开始。",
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
