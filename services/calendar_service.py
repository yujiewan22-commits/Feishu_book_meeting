from datetime import datetime

from config import TIMEZONE, JOIN_MEETING_PERMISSION
from services.feishu_http import FeishuUserHttp


class CalendarService:
    def __init__(self):
        self.http = FeishuUserHttp()

    def get_primary_calendar_id(self) -> str:
        return "primary"

    def create_event(
        self,
        *,
        calendar_id: str,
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
                    "allow_attendees_start": True,
                },
            },
        }

        data = self.http.request(
            "POST",
            f"/open-apis/calendar/v4/calendars/{calendar_id}/events",
            params={"user_id_type": "open_id"},
            json=body,
        )
        return data["data"]["event"]

    def add_user_attendee(
        self,
        *,
        calendar_id: str,
        event_id: str,
        attendee_user_id: str,
        user_id_type: str = "open_id",
        need_notification: bool = True,
    ) -> dict:
        body = {
            "attendees": [
                {
                    "type": "user",
                    "user_id": attendee_user_id,
                }
            ],
            "need_notification": need_notification,
        }

        data = self.http.request(
            "POST",
            f"/open-apis/calendar/v4/calendars/{calendar_id}/events/{event_id}/attendees",
            params={"user_id_type": user_id_type},
            json=body,
        )
        return data["data"]

    def create_event_with_attendee(
        self,
        *,
        summary: str,
        start_at: datetime,
        end_at: datetime,
        attendee_user_id: str,
        description: str = "",
    ) -> dict:
        calendar_id = self.get_primary_calendar_id()

        event = self.create_event(
            calendar_id=calendar_id,
            summary=summary,
            start_at=start_at,
            end_at=end_at,
            description=description,
        )

        event_id = event["event_id"]

        attendee_result = self.add_user_attendee(
            calendar_id=calendar_id,
            event_id=event_id,
            attendee_user_id=attendee_user_id,
        )

        return {
            "calendar_id": calendar_id,
            "event": event,
            "attendee_result": attendee_result,
        }
