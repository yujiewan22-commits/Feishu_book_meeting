from dataclasses import dataclass


@dataclass
class BookingState:
    """
    单个 B 用户的一次会议预约状态。

    step:
        idle
        → 尚未进入会议预约

        title
        → 缺少会议主题

        start
        → 缺少开始时间

        end
        → 缺少结束时间

        ready
        → 会议信息完整，可以创建会议
    """

    step: str = "idle"

    title: str = ""

    start_text: str = ""

    end_text: str = ""


class StateManager:
    """
    B 企业机器人会议预约状态管理器。

    key:
        sender.open_id

    value:
        BookingState
    """

    def __init__(self):

        self._states = {}


    def get(
        self,
        user_open_id: str,
    ) -> BookingState:
        """
        获取用户当前状态。

        第一次访问时自动创建 idle 状态。
        """

        return self._states.setdefault(
            user_open_id,
            BookingState(),
        )


    def start(
        self,
        user_open_id: str,
    ):
        """
        开始一次新的会议预约。

        此时三个业务字段均为空，
        因此下一步自然是等待 title。
        """

        self._states[user_open_id] = (
            BookingState(
                step="title"
            )
        )


    def reset(
        self,
        user_open_id: str,
    ):
        """
        清除用户当前预约状态。
        """

        self._states.pop(
            user_open_id,
            None,
        )


    def merge_parsed(
        self,
        user_open_id: str,
        parsed: dict,
    ) -> BookingState:
        """
        将 Dify 本轮解析出的字段，
        合并进入当前 BookingState。

        原则：

        1. Dify 返回非空字段
           → 更新当前状态

        2. Dify 返回空字符串
           → 保留之前已经收集的信息

        这样可以支持多轮对话。
        """

        state = self.get(
            user_open_id
        )

        title = (
            parsed.get("title")
            or ""
        ).strip()

        start_text = (
            parsed.get("start_text")
            or ""
        ).strip()

        end_text = (
            parsed.get("end_text")
            or ""
        ).strip()


        if title:
            state.title = title

        if start_text:
            state.start_text = start_text

        if end_text:
            state.end_text = end_text


        self.refresh_step(
            user_open_id
        )

        return state


    def refresh_step(
        self,
        user_open_id: str,
    ) -> str:
        """
        根据当前已经收集到的字段，
        自动计算下一步状态。

        不再依赖严格的：

        title
        → start
        → end

        而是根据缺失字段决定 step。
        """

        state = self.get(
            user_open_id
        )

        if not state.title:

            state.step = "title"

        elif not state.start_text:

            state.step = "start"

        elif not state.end_text:

            state.step = "end"

        else:

            state.step = "ready"


        return state.step