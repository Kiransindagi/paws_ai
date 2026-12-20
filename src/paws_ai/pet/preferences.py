from dataclasses import dataclass
from enum import StrEnum


class Personality(StrEnum):
    PLAYFUL = "playful"
    CALM = "calm"
    CURIOUS = "curious"


@dataclass(frozen=True)
class PetPreferences:
    personality: Personality = Personality.CURIOUS
    autonomous_behavior_enabled: bool = True
    cursor_interaction_enabled: bool = True
    animation_frequency: int = 60
    movement_frequency: int = 60
    sleep_enabled: bool = True
    interaction_sensitivity: int = 75
    pet_enabled: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.personality, Personality):
            raise ValueError("personality must be a Personality value")
        for name in (
            "animation_frequency",
            "movement_frequency",
            "interaction_sensitivity",
        ):
            value = getattr(self, name)
            if type(value) is not int or not 0 <= value <= 100:
                raise ValueError(f"{name} must be an integer from 0 to 100")
        for name in (
            "autonomous_behavior_enabled",
            "cursor_interaction_enabled",
            "sleep_enabled",
            "pet_enabled",
        ):
            if not isinstance(getattr(self, name), bool):
                raise ValueError(f"{name} must be a bool")
