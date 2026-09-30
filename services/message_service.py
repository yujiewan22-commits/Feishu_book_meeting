import json
from lark_oapi.api.im.v1 import CreateMessageRequest, CreateMessageRequestBody
from services.feishu_clients import api_client_b


def send_text_to_chat(chat_id: str, text: str):
    request = (
        CreateMessageRequest.builder()
        .receive_id_type("chat_id")
        .request_body(
            CreateMessageRequestBody.builder()
            .receive_id(chat_id)
            .msg_type("text")
            .content(json.dumps({"text": text}, ensure_ascii=False))
            .build()
        )
        .build()
    )
    response = api_client_b.im.v1.message.create(request)
    if not response.success():
        raise RuntimeError(
            f"B 机器人发送消息失败：code={response.code}, "
            f"msg={response.msg}, log_id={response.get_log_id()}"
        )
    return response
