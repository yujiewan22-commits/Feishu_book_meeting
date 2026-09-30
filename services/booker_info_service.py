import json
import lark_oapi as lark
from lark_oapi.api.contact.v3 import GetUserRequest
from services.feishu_clients import api_client_b


def get_booker_info_by_open_id(booker_open_id: str) -> dict:
    request = (
        GetUserRequest.builder()
        .user_id(booker_open_id)
        .user_id_type("open_id")
        .department_id_type("open_department_id")
        .build()
    )
    response = api_client_b.contact.v3.user.get(request)

    if not response.success():
        raise RuntimeError(
            f"B 侧查询预约人失败：code={response.code}, "
            f"msg={response.msg}, log_id={response.get_log_id()}"
        )

    payload = json.loads(lark.JSON.marshal(response.data))
    user = payload.get("user") or payload

    return {
        "source_open_id": booker_open_id,
        "name": user.get("name") or user.get("nickname") or "",
        "enterprise_email": user.get("enterprise_email") or "",
        "email": user.get("email") or "",
        "mobile": user.get("mobile") or "",
        "user_id": user.get("user_id") or "",
    }
