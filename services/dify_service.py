from datetime import datetime

import requests

from zoneinfo import ZoneInfo

from config import (
    DIFY_API_KEY,
    DIFY_API_URL,
    TIMEZONE,
)


class DifyService:
    """
    Dify 会议自然语言解析服务。

    只负责：

    用户自然语言
        ↓
    Dify Workflow
        ↓
    title / start_text / end_text

    不负责：
    - 状态机
    - 飞书身份解析
    - 日程创建
    - 参与人添加
    """


    def parse_booking_message(
        self,
        *,
        text: str,
        current_state,
        user_id: str,
    ) -> dict:
        """
        解析用户当前这一轮消息。

        current_state 用于给大模型提供已有会议上下文。

        例如：

        已有：
            start_text = 2026-10-03 20:00

        用户本轮说：
            一个小时

        模型即可计算：
            end_text = 2026-10-03 21:00
        """

        current_date = (
            datetime.now(
                ZoneInfo(TIMEZONE)
            )
            .strftime(
                "%Y-%m-%d"
            )
        )


        payload = {
            "inputs": {

                "user_input":
                    text,

                "current_date":
                    current_date,

                "current_step":
                    current_state.step,

                "current_title":
                    current_state.title,

                "current_start_text":
                    current_state.start_text,

                "current_end_text":
                    current_state.end_text,
            },

            "response_mode":
                "blocking",

            "user":
                user_id,
        }


        response = requests.post(
            DIFY_API_URL,

            headers={
                "Authorization":
                    f"Bearer {DIFY_API_KEY}",

                "Content-Type":
                    "application/json",
            },

            json=payload,

            timeout=30,
        )


        if response.status_code != 200:

            raise RuntimeError(
                "Dify HTTP 调用失败："
                f"HTTP "
                f"{response.status_code} "
                f"{response.text}"
            )


        try:

            result = response.json()

        except Exception:

            raise RuntimeError(
                "Dify 返回非 JSON："
                f"{response.text}"
            )


        data = (
            result.get(
                "data",
                {}
            )
        )


        if (
            data.get("status")
            != "succeeded"
        ):

            raise RuntimeError(
                "Dify Workflow 执行失败："
                f"{data.get('error')}"
            )


        outputs = (
            data.get(
                "outputs",
                {}
            )
        )


        return {
            "title":
                outputs.get(
                    "title"
                )
                or "",

            "start_text":
                outputs.get(
                    "start_text"
                )
                or "",

            "end_text":
                outputs.get(
                    "end_text"
                )
                or "",
        }