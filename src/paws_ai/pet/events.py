from dataclasses import dataclass
from enum import StrEnum


class PetEventType(StrEnum):
    PRODUCTIVITY_SESSION_STARTED = "productivity_session_started"
    PRODUCTIVITY_SESSION_COMPLETED = "productivity_session_completed"
    USER_INACTIVE = "user_inactive"
    BREAK_TIME = "break_time"
    BREAK_SUGGESTED = "break_suggested"
    GOAL_COMPLETED = "goal_completed"
    LONG_WORKING_SESSION = "long_working_session"


@dataclass(frozen=True)
class PetEvent:
    type: PetEventType

