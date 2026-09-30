from dataclasses import dataclass


@dataclass
class BookingState:
    step: str = "idle"
    title: str = ""
    start_text: str = ""
    end_text: str = ""


class StateManager:
    def __init__(self):
        self._states: dict[str, BookingState] = {}

    def get(self, user_open_id: str) -> BookingState:
        return self._states.setdefault(user_open_id, BookingState())

    def start(self, user_open_id: str):
        self._states[user_open_id] = BookingState(step="title")

    def reset(self, user_open_id: str):
        self._states.pop(user_open_id, None)

    def set_title(self, user_open_id: str, title: str):
        state = self.get(user_open_id)
        state.title = title
        state.step = "start"

    def set_start(self, user_open_id: str, start_text: str):
        state = self.get(user_open_id)
        state.start_text = start_text
        state.step = "end"
