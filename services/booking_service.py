from services.booker_info_service import get_booker_info_by_open_id
from services.calendar_service import CalendarService
from services.related_user_service import RelatedUserService


class BookingService:
    def __init__(self):
        self.related_user_service = RelatedUserService()
        self.calendar_service = CalendarService()

    def create_booking(
        self,
        *,
        booker_open_id: str,
        title: str,
        start_at,
        end_at,
    ) -> dict:
        booker = get_booker_info_by_open_id(booker_open_id)

        related_user = self.related_user_service.resolve(booker)

        event = self.calendar_service.create_event(
            summary=title,
            start_at=start_at,
            end_at=end_at,
            description=f"预约人：{booker.get('name') or related_user['name']}",
        )

        attendee_result = self.calendar_service.add_user_attendee(
            event_id=event["event_id"],
            attendee_open_id=related_user["open_id"],
        )

        return {
            "booker": booker,
            "related_user": related_user,
            "event": event,
            "attendee_result": attendee_result,
        }
