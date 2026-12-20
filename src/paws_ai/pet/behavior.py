import logging
import math
import random
import time
from dataclasses import dataclass
from enum import IntEnum, StrEnum

from paws_ai.pet.events import PetEvent, PetEventType
from paws_ai.pet.preferences import Personality, PetPreferences

logger = logging.getLogger(__name__)


class PetBehavior(StrEnum):
    IDLE = "idle"
    WALKING = "walking"
    JUMPING = "jumping"
    THINKING = "thinking"
    CURIOUS = "curious"
    LOOKING = "looking"
    SITTING = "sitting"
    EATING = "eating"
    INTERACTING = "interacting"
    SLEEPING = "sleeping"
    EXCITED = "excited"
    WORKING = "working"


class BehaviorPriority(IntEnum):
    AUTONOMOUS = 10
    PRODUCTIVITY = 20
    USER_INTERACTION = 40


@dataclass(frozen=True)
class BehaviorPose:
    offset_x: float = 0.0
    offset_y: float = 0.0
    rotation_degrees: float = 0.0


_PERSONALITY_WEIGHTS: dict[Personality, dict[PetBehavior, int]] = {
    Personality.PLAYFUL: {
        PetBehavior.IDLE: 5,
        PetBehavior.THINKING: 1,
        PetBehavior.CURIOUS: 4,
        PetBehavior.LOOKING: 3,
        PetBehavior.SITTING: 1,
        PetBehavior.SLEEPING: 1,
        PetBehavior.EXCITED: 4,
        PetBehavior.WORKING: 1,
        PetBehavior.JUMPING: 3,
        PetBehavior.EATING: 2,
    },
    Personality.CALM: {
        PetBehavior.IDLE: 8,
        PetBehavior.THINKING: 3,
        PetBehavior.CURIOUS: 2,
        PetBehavior.LOOKING: 2,
        PetBehavior.SITTING: 6,
        PetBehavior.SLEEPING: 5,
        PetBehavior.EXCITED: 1,
        PetBehavior.WORKING: 4,
        PetBehavior.JUMPING: 1,
        PetBehavior.EATING: 2,
    },
    Personality.CURIOUS: {
        PetBehavior.IDLE: 5,
        PetBehavior.THINKING: 2,
        PetBehavior.CURIOUS: 4,
        PetBehavior.LOOKING: 7,
        PetBehavior.SITTING: 2,
        PetBehavior.SLEEPING: 2,
        PetBehavior.EXCITED: 2,
        PetBehavior.WORKING: 2,
        PetBehavior.JUMPING: 2,
        PetBehavior.EATING: 3,
    },
}


@dataclass(frozen=True)
class _PersonalityProfile:
    idle_interval: tuple[float, float]
    movement_interval: tuple[float, float]
    state_duration: tuple[float, float]
    cursor_approach_probability: float
    movement_speed_multiplier: float


_PERSONALITY_PROFILES = {
    Personality.PLAYFUL: _PersonalityProfile(
        (3.0, 6.0), (2.0, 4.0), (1.8, 3.0), 0.42, 1.08
    ),
    Personality.CALM: _PersonalityProfile(
        (8.0, 14.0), (6.0, 10.0), (3.0, 6.0), 0.08, 0.82
    ),
    Personality.CURIOUS: _PersonalityProfile(
        (4.0, 8.0), (3.0, 5.0), (2.0, 4.0), 0.28, 1.0
    ),
}

_BEHAVIOR_COOLDOWNS = {
    PetBehavior.CURIOUS: 4.0,
    PetBehavior.LOOKING: 3.0,
    PetBehavior.SITTING: 6.0,
    PetBehavior.SLEEPING: 25.0,
    PetBehavior.EXCITED: 10.0,
    PetBehavior.JUMPING: 8.0,
    PetBehavior.EATING: 12.0,
}


class BehaviorController:
    """Select personality-weighted states and arbitrate temporary reactions."""

    _JUMP_DURATION = 1.33
    _CALL_DURATION = 1.6
    _EAT_DURATION = 3.0

    def __init__(
        self,
        rng: random.Random | None = None,
        start_time: float | None = None,
        preferences: PetPreferences | None = None,
    ) -> None:
        self._rng = rng or random.Random()
        self._preferences = preferences or PetPreferences()
        started_at = time.monotonic() if start_time is None else start_time
        self._behavior = PetBehavior.IDLE
        self._previous_behavior: PetBehavior | None = None
        self._state_started_at = started_at
        self._next_behavior_at = started_at + self._idle_interval()
        self._next_walk_at = started_at + self._movement_delay()
        self._priority_until = started_at
        self._current_priority = BehaviorPriority.AUTONOMOUS
        self._cooldowns: dict[PetBehavior, float] = {}
        self._event_cooldowns: dict[PetEventType, float] = {}
        self._click_cooldown_until = started_at
        self._cursor_approach_until = started_at
        self._settle_until = started_at
        self._paused = False
        self._visible = True
        self._dragging = False

    @property
    def behavior(self) -> PetBehavior:
        return self._behavior

    @property
    def previous_behavior(self) -> PetBehavior | None:
        return self._previous_behavior

    @property
    def state_started_at(self) -> float:
        return self._state_started_at

    @property
    def preferences(self) -> PetPreferences:
        return self._preferences

    @property
    def movement_speed_multiplier(self) -> float:
        return _PERSONALITY_PROFILES[
            self._preferences.personality
        ].movement_speed_multiplier

    def idle_behavior_weights(self, now: float) -> dict[PetBehavior, int]:
        if self._preferences.animation_frequency == 0:
            return {PetBehavior.IDLE: 1}

        weights = _PERSONALITY_WEIGHTS[self._preferences.personality].copy()
        if not self._preferences.sleep_enabled:
            weights.pop(PetBehavior.SLEEPING, None)

        eligible = {
            behavior: weight
            for behavior, weight in weights.items()
            if behavior is not self._behavior
            and behavior is not self._previous_behavior
            and now >= self._cooldowns.get(behavior, 0.0)
        }
        return eligible or {PetBehavior.IDLE: 1}

    def choose_idle_behavior(self, now: float) -> PetBehavior:
        weights = self.idle_behavior_weights(now)
        choices = tuple(weights)
        return self._rng.choices(
            choices,
            weights=tuple(weights[behavior] for behavior in choices),
            k=1,
        )[0]

    def configure(self, preferences: PetPreferences, now: float) -> None:
        was_enabled = self._preferences.autonomous_behavior_enabled
        self._preferences = preferences
        if not preferences.autonomous_behavior_enabled:
            self._current_priority = BehaviorPriority.AUTONOMOUS
            self._priority_until = now
            self._force_behavior(PetBehavior.IDLE, now)
            self._next_behavior_at = math.inf
            self._next_walk_at = math.inf
            return
        if not was_enabled and not self._paused and self._visible:
            self._schedule_resume(now)
        elif (
            self._behavior is PetBehavior.SLEEPING
            and not preferences.sleep_enabled
        ):
            self._current_priority = BehaviorPriority.AUTONOMOUS
            self._priority_until = now
            self._force_behavior(PetBehavior.IDLE, now)
            self._next_behavior_at = now + self._idle_interval()
        else:
            self._next_behavior_at = now + self._idle_interval()
            if self._behavior is not PetBehavior.WALKING:
                self._next_walk_at = now + self._movement_delay()

    def set_behavior(
        self,
        behavior: PetBehavior,
        now: float,
        *,
        priority: BehaviorPriority = BehaviorPriority.AUTONOMOUS,
        duration: float | None = None,
    ) -> bool:
        if behavior is self._behavior:
            return False
        if self._dragging and priority < BehaviorPriority.USER_INTERACTION:
            return False
        if self._paused and priority < BehaviorPriority.USER_INTERACTION:
            return False
        if not self._visible and priority < BehaviorPriority.USER_INTERACTION:
            return False
        if now < self._priority_until and priority < self._current_priority:
            return False

        previous = self._behavior
        self._previous_behavior = previous
        cooldown = _BEHAVIOR_COOLDOWNS.get(previous, 0.0)
        if cooldown:
            self._cooldowns[previous] = now + cooldown

        self._behavior = behavior
        self._state_started_at = now
        self._current_priority = priority
        state_duration = self._behavior_duration(behavior) if duration is None else duration
        self._priority_until = (
            now + state_duration
            if priority > BehaviorPriority.AUTONOMOUS
            else now
        )
        self._next_behavior_at = (
            math.inf if behavior is PetBehavior.WALKING else now + state_duration
        )
        if behavior is PetBehavior.WALKING:
            self._next_walk_at = math.inf
        elif previous is PetBehavior.WALKING:
            self._next_walk_at = now + self._movement_delay()
        logger.debug(
            "Pet behavior changed from %s to %s",
            previous.value,
            behavior.value,
        )
        return True

    def update(self, now: float) -> PetBehavior:
        if (
            self._paused
            or not self._visible
            or self._dragging
            or not self._preferences.autonomous_behavior_enabled
        ):
            return self._behavior
        if now < self._priority_until:
            return self._behavior
        if self._current_priority > BehaviorPriority.AUTONOMOUS:
            self._current_priority = BehaviorPriority.AUTONOMOUS
            self._next_behavior_at = now
        if (
            self._behavior is not PetBehavior.WALKING
            and now >= self._next_behavior_at
            and not self.set_behavior(self.choose_idle_behavior(now), now)
        ):
            self._next_behavior_at = now + self._idle_interval()
        return self._behavior

    def should_start_walking(self, now: float) -> bool:
        return (
            self._behavior is not PetBehavior.WALKING
            and self._preferences.autonomous_behavior_enabled
            and self._preferences.movement_frequency > 0
            and not self._paused
            and self._visible
            and not self._dragging
            and now >= self._priority_until
            and now >= self._settle_until
            and now >= self._next_walk_at
        )

    def should_approach_cursor(
        self,
        now: float,
        distance: float,
        radius: float,
    ) -> bool:
        if (
            not self._preferences.cursor_interaction_enabled
            or self._preferences.interaction_sensitivity == 0
            or now < self._cursor_approach_until
            or distance > radius
            or not self._preferences.autonomous_behavior_enabled
        ):
            return False

        profile = _PERSONALITY_PROFILES[self._preferences.personality]
        probability = (
            profile.cursor_approach_probability
            * self._preferences.interaction_sensitivity
            / 100.0
        )
        self._cursor_approach_until = now + self._rng.uniform(18.0, 36.0)
        return self._rng.random() < probability

    def start_walking(self, now: float) -> bool:
        return self.set_behavior(PetBehavior.WALKING, now)

    def stop_walking(self, now: float) -> None:
        self.set_behavior(self.choose_idle_behavior(now), now)
        self._next_walk_at = now + self._movement_delay()

    def handle_click(self, now: float) -> bool:
        if (
            not self._preferences.cursor_interaction_enabled
            or self._preferences.interaction_sensitivity == 0
            or now < self._click_cooldown_until
            or self._dragging
            or not self._visible
        ):
            return False
        chance = self._preferences.interaction_sensitivity / 100.0
        if self._rng.random() > chance:
            return False
        self._click_cooldown_until = now + 0.45
        return self.set_behavior(
            PetBehavior.INTERACTING,
            now,
            priority=BehaviorPriority.USER_INTERACTION,
            duration=self._CALL_DURATION,
        )

    def handle_drag_release(self, now: float) -> bool:
        self.end_drag(now)
        if (
            not self._preferences.cursor_interaction_enabled
            or self._preferences.interaction_sensitivity == 0
        ):
            return False
        return self.set_behavior(
            PetBehavior.CURIOUS,
            now,
            priority=BehaviorPriority.USER_INTERACTION,
            duration=2.2,
        )

    def handle_event(self, event: PetEvent, now: float) -> bool:
        event_behaviors = {
            PetEventType.PRODUCTIVITY_SESSION_STARTED: PetBehavior.WORKING,
            PetEventType.PRODUCTIVITY_SESSION_COMPLETED: PetBehavior.IDLE,
            PetEventType.USER_INACTIVE: (
                PetBehavior.SLEEPING
                if self._preferences.sleep_enabled
                else PetBehavior.IDLE
            ),
            PetEventType.BREAK_TIME: PetBehavior.CURIOUS,
            PetEventType.BREAK_SUGGESTED: PetBehavior.CURIOUS,
            PetEventType.GOAL_COMPLETED: PetBehavior.JUMPING,
            PetEventType.LONG_WORKING_SESSION: PetBehavior.THINKING,
        }
        cooldown = self._event_cooldowns.get(event.type, 0.0)
        if now < cooldown:
            return False
        duration = self._behavior_duration(event_behaviors[event.type])
        handled = self.set_behavior(
            event_behaviors[event.type],
            now,
            priority=BehaviorPriority.PRODUCTIVITY,
            duration=duration,
        )
        if handled:
            self._event_cooldowns[event.type] = now + 2.0
        return handled

    def pause(self, now: float) -> None:
        self._paused = True
        self._current_priority = BehaviorPriority.AUTONOMOUS
        self._priority_until = now
        self._force_behavior(PetBehavior.IDLE, now)
        self._next_behavior_at = math.inf
        self._next_walk_at = math.inf

    def resume(self, now: float) -> None:
        self._paused = False
        if self._visible and self._preferences.autonomous_behavior_enabled:
            self._schedule_resume(now)

    def begin_drag(self, now: float) -> None:
        self._dragging = True
        self._current_priority = BehaviorPriority.AUTONOMOUS
        self._priority_until = now
        self._force_behavior(PetBehavior.IDLE, now)
        self._next_behavior_at = math.inf
        self._next_walk_at = math.inf

    def end_drag(self, now: float) -> None:
        self._dragging = False
        self._force_behavior(PetBehavior.IDLE, now)
        self._settle_until = now + self._rng.uniform(0.7, 1.2)
        self._next_behavior_at = self._settle_until
        self._next_walk_at = self._settle_until + self._rng.uniform(0.8, 1.6)

    def set_visible(self, visible: bool, now: float) -> None:
        if self._visible == visible:
            return
        self._visible = visible
        if visible:
            if not self._paused and self._preferences.autonomous_behavior_enabled:
                self._schedule_resume(now)
            return
        self._dragging = False
        self._current_priority = BehaviorPriority.AUTONOMOUS
        self._priority_until = now
        self._force_behavior(PetBehavior.IDLE, now)
        self._next_behavior_at = math.inf
        self._next_walk_at = math.inf

    def pose(self, now: float, direction: int = 1) -> BehaviorPose:
        elapsed = max(0.0, now - self._state_started_at)
        phase = elapsed

        if self._behavior is PetBehavior.IDLE:
            return BehaviorPose(
                offset_x=math.sin(phase * 0.8) * 1.5,
                offset_y=math.sin(phase * 2.0) * 2.0,
            )
        if self._behavior is PetBehavior.WALKING:
            return BehaviorPose(
                offset_y=-abs(math.sin(phase * 8.0)) * 2.5,
                rotation_degrees=direction * 1.2,
            )
        if self._behavior is PetBehavior.JUMPING:
            progress = min(elapsed / self._JUMP_DURATION, 1.0)
            return BehaviorPose(offset_y=-10.0 * math.sin(math.pi * progress))
        if self._behavior is PetBehavior.THINKING:
            return BehaviorPose(
                offset_y=math.sin(phase * 1.1),
                rotation_degrees=-3.5,
            )
        if self._behavior in (PetBehavior.CURIOUS, PetBehavior.LOOKING):
            return BehaviorPose(
                offset_x=math.sin(phase * 1.8) * 2.5,
                rotation_degrees=5.0 + math.sin(phase * 1.7),
            )
        if self._behavior is PetBehavior.SLEEPING:
            return BehaviorPose(offset_y=math.sin(phase * 0.9) * 0.8)
        if self._behavior is PetBehavior.EXCITED:
            return BehaviorPose(
                offset_y=-abs(math.sin(phase * 6.0)) * 4.0,
                rotation_degrees=math.sin(phase * 4.0) * 1.2,
            )
        if self._behavior is PetBehavior.INTERACTING:
            return BehaviorPose(rotation_degrees=math.sin(phase * 3.0) * 1.5)
        return BehaviorPose(
            offset_y=math.sin(phase * 2.5),
            rotation_degrees=-2.0,
        )

    def _behavior_duration(self, behavior: PetBehavior) -> float:
        if behavior is PetBehavior.JUMPING:
            return self._JUMP_DURATION
        if behavior is PetBehavior.INTERACTING:
            return self._CALL_DURATION
        if behavior is PetBehavior.EATING:
            return self._EAT_DURATION
        if behavior is PetBehavior.SLEEPING:
            return self._rng.uniform(12.0, 24.0)
        if behavior is PetBehavior.SITTING:
            return self._rng.uniform(4.0, 8.0)

        state_interval = _PERSONALITY_PROFILES[
            self._preferences.personality
        ].state_duration
        scale = self._frequency_scale(
            self._preferences.animation_frequency
        )
        return self._rng.uniform(*state_interval) * scale

    def _idle_interval(self) -> float:
        interval = _PERSONALITY_PROFILES[
            self._preferences.personality
        ].idle_interval
        scale = self._frequency_scale(
            self._preferences.animation_frequency
        )
        return self._rng.uniform(*interval) * scale

    def _movement_delay(self) -> float:
        if self._preferences.movement_frequency == 0:
            return math.inf
        interval = _PERSONALITY_PROFILES[
            self._preferences.personality
        ].movement_interval
        scale = self._frequency_scale(self._preferences.movement_frequency)
        return self._rng.uniform(*interval) * scale

    @staticmethod
    def _frequency_scale(frequency: int) -> float:
        return 1.0 + (100 - frequency) / 50.0

    def _schedule_resume(self, now: float) -> None:
        self._current_priority = BehaviorPriority.AUTONOMOUS
        self._priority_until = now
        self._force_behavior(PetBehavior.IDLE, now)
        self._next_behavior_at = now + self._idle_interval()
        self._next_walk_at = now + self._movement_delay()

    def _force_behavior(self, behavior: PetBehavior, now: float) -> None:
        previous = self._behavior
        self._previous_behavior = previous if previous is not behavior else None
        self._behavior = behavior
        self._state_started_at = now

