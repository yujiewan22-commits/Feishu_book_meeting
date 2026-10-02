from services.dify_service import (
    DifyService
)

from state.state_manager import (
    StateManager
)


state_manager = StateManager()

dify_service = DifyService()

user_id = "test-user"


state_manager.start(
    user_id
)


while True:

    state = state_manager.get(
        user_id
    )

    print(
        "\n当前状态：",
        state
    )

    text = input(
        "\n用户："
    ).strip()

    if text == "exit":
        break


    parsed = (
        dify_service
        .parse_booking_message(
            text=text,
            current_state=state,
            user_id=user_id,
        )
    )


    print(
        "\nDify 本轮解析：",
        parsed
    )


    state = (
        state_manager
        .merge_parsed(
            user_id,
            parsed,
        )
    )


    print(
        "\n合并后的状态：",
        state
    )


    if state.step == "title":

        print(
            "\n机器人："
            "请告诉我会议主题。"
        )


    elif state.step == "start":

        print(
            "\n机器人："
            "请告诉我会议开始时间。"
        )


    elif state.step == "end":

        print(
            "\n机器人："
            "请告诉我会议结束时间"
            "或会议时长。"
        )


    elif state.step == "ready":

        print(
            "\n✅ 会议信息完整"
        )

        print(
            {
                "title":
                    state.title,

                "start_text":
                    state.start_text,

                "end_text":
                    state.end_text,
            }
        )

        break