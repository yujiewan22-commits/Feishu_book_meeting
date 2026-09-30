from datetime import datetime
from config import (
    ALLOW_ATTENDEES_START,
    JOIN_MEETING_PERMISSION,
    TIMEZONE,
)
from services.feishu_user_http import FeishuUserHttp


class CalendarService:
    def __init__(self):
        self.http = FeishuUserHttp()

    def create_event(
        self,
        *,
        summary: str,
        start_at: datetime,
        end_at: datetime,
        description: str = "",
    ) -> dict:
        if end_at <= start_at:
            raise ValueError("结束时间必须晚于开始时间")

        body = {
            "summary": summary,
            "description": description,
            "start_time": {
                "timestamp": str(int(start_at.timestamp())),
                "timezone": TIMEZONE,
            },
            "end_time": {
                "timestamp": str(int(end_at.timestamp())),
                "timezone": TIMEZONE,
            },
            "vchat": {
                "vc_type": "vc",
                "meeting_settings": {
                    "join_meeting_permission": JOIN_MEETING_PERMISSION,
                    "allow_attendees_start": ALLOW_ATTENDEES_START,
                },
            },
        }

        data = self.http.request(
            "POST",
            "/open-apis/calendar/v4/calendars/primary/events",
            params={"user_id_type": "open_id"},
            json=body,
        )
        return data["data"]["event"]

    def add_user_attendee(
        self,
        *,
        event_id: str,
        attendee_open_id: str,
    ) -> dict:
        data = self.http.request(
            "POST",
            f"/open-apis/calendar/v4/calendars/primary/events/{event_id}/attendees",
            params={"user_id_type": "open_id"},
            json={
                "attendees": [
                    {
                        "type": "user",
                        "user_id": attendee_open_id,
                    }
                ],
                "need_notification": True,
            },
        )
        return data["data"]
