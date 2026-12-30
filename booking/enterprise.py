"""Enterprise B identifies the sender. Enterprise A owns the calendar event."""
from dataclasses import dataclass, field
from datetime import datetime
import json
from pathlib import Path
from uuid import UUID
from hashlib import sha256
from zoneinfo import ZoneInfo

from dotenv import dotenv_values
from feishu import FeishuCLI


@dataclass(frozen=True)
class Settings:
    app_b: str
    secret_b: str = field(repr=False)
    tenant_b: str
    dify_url: str
    dify_key: str = field(repr=False)
    timezone: str = "Asia/Shanghai"
    join_permission: str = "only_event_attendees"
    allow_start: bool = True

    @classmethod
    def load(cls):
        env = dotenv_values(Path(__file__).with_name(".env"), interpolate=False)
        required = ["APP_ID_B", "APP_SECRET_B"]
        missing = [name for name in required if not (env.get(name) or "").strip()]
        if missing:
            raise ValueError("请在 feishumeeting_tool/booking/.env 填写 " + ", ".join(missing))
        zone = env.get("TIMEZONE") or "Asia/Shanghai"
        try:
            ZoneInfo(zone)
        except KeyError as e:
            raise ValueError("预约时区无效，请检查 TIMEZONE") from e
        return cls(env["APP_ID_B"], env["APP_SECRET_B"], env.get("B_TENANT_ID") or "",
                   env.get("DIFY_API_URL") or "", env.get("DIFY_API_KEY") or "", zone,
                   env.get("JOIN_MEETING_PERMISSION") or "only_event_attendees",
                   (env.get("ALLOW_ATTENDEES_START") or "true").lower() in {"true", "yes", "1", "on"})


class EnterpriseB:
    def __init__(self, settings: Settings):
        import lark_oapi as lark
        self.client = (lark.Client.builder().app_id(settings.app_b).app_secret(settings.secret_b)
                       .log_level(lark.LogLevel.ERROR).build())

    def booker(self, sender: str) -> dict:
        from lark_oapi.api.contact.v3 import GetUserRequest
        request = (GetUserRequest.builder().user_id(sender).user_id_type("open_id")
                   .department_id_type("open_department_id").build())
        response = self.client.contact.v3.user.get(request)
        if not response.success():
            raise ValueError(f"B 企业查询预约人失败（{response.code}）")
        user = response.data.user
        return {"name": user.name or getattr(user, "nickname", ""),
                "enterprise_email": user.enterprise_email, "email": user.email, "mobile": user.mobile}

    def send(self, chat_id: str, text: str) -> None:
        from lark_oapi.api.im.v1 import CreateMessageRequest, CreateMessageRequestBody
        body = (CreateMessageRequestBody.builder().receive_id(chat_id).msg_type("text")
                .content(json.dumps({"text": text}, ensure_ascii=False)).build())
        request = CreateMessageRequest.builder().receive_id_type("chat_id").request_body(body).build()
        response = self.client.im.v1.message.create(request)
        if not response.success():
            raise ValueError(f"B 企业机器人发送消息失败（{response.code}）")


class EnterpriseA:
    def __init__(self, cli: FeishuCLI, settings: Settings):
        self.cli = cli
        self.settings = settings

    def post(self, path: str, body: dict, **params) -> dict:
        return self.cli.run_json("api", "POST", "/open-apis/" + path, "--as", "user",
                                 "--params", json.dumps({"user_id_type": "open_id", **params}),
                                 "--data", json.dumps(body, ensure_ascii=False))

    def search(self, query: str) -> list[dict]:
        data = self.post("contact/v3/users/search", {"query": query, "page_size": 20})
        if data.get("has_more"):
            raise LookupError("匹配过多，请使用更准确的姓名、邮箱或手机号。")
        results = []
        for item in data.get("items") or []:
            meta = item.get("meta_data") or {}
            tenant = str(meta.get("tenant_id") or "")
            if not meta.get("is_cross_tenant") or not item.get("id"):
                continue
            if self.settings.tenant_b and tenant != self.settings.tenant_b:
                continue
            names = meta.get("i18n_names") or {}
            name = names.get("zh_cn") or names.get("zh_tw") or names.get("en_us") or ""
            results.append({"name": name, "open_id": item["id"], "tenant_id": tenant})
        return results

    def resolve(self, booker: dict) -> dict:
        seen = set()
        name = (booker.get("name") or "").strip()
        for key in ("enterprise_email", "email", "mobile", "name"):
            query = (booker.get(key) or "").strip()
            if not query or query in seen:
                continue
            seen.add(query)
            candidates = self.search(query)
            exact = [c for c in candidates if name and c["name"] == name]
            if len(exact) == 1:
                return exact[0]
            if key != "name" and len(candidates) == 1:
                return candidates[0]
        raise LookupError("无法唯一确定关联组织中的预约人，请联系管理员核对通讯录。")

    def create(self, title: str, start: datetime, end: datetime, booker: str, message_id: str) -> dict:
        if end <= start:
            raise ValueError("结束时间必须晚于开始时间")
        settings = self.settings
        # A replay of the same B message must use the same calendar creation key.
        seed = f"{settings.app_b}|{message_id}".encode()
        key = str(UUID(bytes=sha256(seed).digest()[:16], version=4))
        body = {
            "summary": title, "description": f"预约人：{booker}",
            "start_time": {"timestamp": str(int(start.timestamp())), "timezone": settings.timezone},
            "end_time": {"timestamp": str(int(end.timestamp())), "timezone": settings.timezone},
            "vchat": {"vc_type": "vc", "meeting_settings": {
                "join_meeting_permission": settings.join_permission,
                "allow_attendees_start": settings.allow_start,
            }},
        }
        return self.post("calendar/v4/calendars/primary/events", body, idempotency_key=key)["event"]

    def invite(self, event_id: str, external_id: str) -> None:
        self.post(f"calendar/v4/calendars/primary/events/{event_id}/attendees", {
            "attendees": [{"type": "user", "user_id": external_id}], "need_notification": True,
        })
