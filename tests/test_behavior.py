import math
import random
import unittest

from paws_ai.behavior import (
    BehaviorController,
    BehaviorPriority,
    PetBehavior,
)
from paws_ai.pet_events import PetEvent, PetEventType
from paws_ai.pet_preferences import Personality, PetPreferences


class BehaviorControllerTests(unittest.TestCase):
    def test_controller_supports_all_requested_behaviors(self) -> None:
        self.assertEqual(
            {behavior.value for behavior in PetBehavior},
            {
                "idle",
                "walking",
                "jumping",
                "thinking",
                "curious",
                "looking",
                "sitting",
                "eating",
                "interacting",
                "sleeping",
                "excited",
                "working",
            },
        )

    def test_idle_interval_pauses_before_walking_resumes(self) -> None:
        controller = BehaviorController(random.Random(4), start_time=0.0)
        controller.start_walking(1.0)
        controller.stop_walking(5.0)

        self.assertNotEqual(controller.behavior, PetBehavior.WALKING)
        self.assertFalse(controller.should_start_walking(5.0))
        self.assertTrue(controller.should_start_walking(20.0))

    def test_resume_uses_a_random_idle_delay_before_walking(self) -> None:
        controller = BehaviorController(random.Random(4), start_time=0.0)
        controller.pause(1.0)
        controller.resume(2.0)

        self.assertNotEqual(controller.behavior, PetBehavior.WALKING)
        self.assertFalse(controller.should_start_walking(2.0))
        self.assertTrue(controller.should_start_walking(20.0))

    def test_every_behavior_produces_a_finite_whole_image_pose(self) -> None:
        controller = BehaviorController(random.Random(7), start_time=0.0)
        for behavior in PetBehavior:
            with self.subTest(behavior=behavior):
                controller.set_behavior(behavior, 1.0)
                pose = controller.pose(1.2)
                self.assertTrue(
                    all(
                        math.isfinite(value)
                        for value in (
                            pose.offset_x,
                            pose.offset_y,
                            pose.rotation_degrees,
                        )
                    )
                )

    def test_jump_pose_moves_the_whole_image_upward(self) -> None:
        controller = BehaviorController(random.Random(3), start_time=0.0)
        controller.set_behavior(PetBehavior.JUMPING, 1.0)

        jump_pose = controller.pose(1.2)
        self.assertLess(jump_pose.offset_y, 0.0)
        self.assertGreaterEqual(jump_pose.offset_y, -10.0)

    def test_personalities_change_weighted_behavior_probabilities(self) -> None:
        playful = BehaviorController(
            random.Random(12),
            start_time=0.0,
            preferences=PetPreferences(personality=Personality.PLAYFUL),
        )
        calm = BehaviorController(
            random.Random(12),
            start_time=0.0,
            preferences=PetPreferences(personality=Personality.CALM),
        )
        curious = BehaviorController(
            random.Random(12),
            start_time=0.0,
            preferences=PetPreferences(personality=Personality.CURIOUS),
        )

        self.assertGreater(
            playful.idle_behavior_weights(0.0)[PetBehavior.JUMPING],
            calm.idle_behavior_weights(0.0)[PetBehavior.JUMPING],
        )
        self.assertGreater(
            calm.idle_behavior_weights(0.0)[PetBehavior.SLEEPING],
            playful.idle_behavior_weights(0.0)[PetBehavior.SLEEPING],
        )
        self.assertGreater(
            curious.idle_behavior_weights(0.0)[PetBehavior.LOOKING],
            calm.idle_behavior_weights(0.0)[PetBehavior.LOOKING],
        )

    def test_weighted_selection_favors_higher_weight_states(self) -> None:
        controller = BehaviorController(
            random.Random(23),
            start_time=0.0,
            preferences=PetPreferences(personality=Personality.PLAYFUL),
        )
        counts = {
            behavior: 0
            for behavior in controller.idle_behavior_weights(0.0)
        }

        for _ in range(1000):
            counts[controller.choose_idle_behavior(0.0)] += 1

        self.assertGreater(counts[PetBehavior.EXCITED], counts[PetBehavior.SLEEPING])

    def test_state_cooldown_expires_before_behavior_becomes_eligible(self) -> None:
        controller = BehaviorController(random.Random(5), start_time=0.0)
        controller.set_behavior(PetBehavior.CURIOUS, 0.0)
        controller.set_behavior(PetBehavior.IDLE, 1.0)
        controller.set_behavior(PetBehavior.THINKING, 2.0)
        controller.set_behavior(PetBehavior.IDLE, 3.0)

        self.assertNotIn(
            PetBehavior.CURIOUS,
            controller.idle_behavior_weights(3.9),
        )
        self.assertIn(
            PetBehavior.CURIOUS,
            controller.idle_behavior_weights(5.0),
        )

    def test_user_reaction_has_priority_over_autonomous_transitions(self) -> None:
        controller = BehaviorController(
            random.Random(8),
            start_time=0.0,
            preferences=PetPreferences(interaction_sensitivity=100),
        )

        self.assertTrue(controller.handle_click(1.0))
        self.assertEqual(controller.behavior, PetBehavior.INTERACTING)
        self.assertFalse(
            controller.set_behavior(
                PetBehavior.IDLE,
                1.1,
                priority=BehaviorPriority.AUTONOMOUS,
            )
        )
        self.assertEqual(controller.behavior, PetBehavior.INTERACTING)
        controller.update(3.0)
        self.assertNotEqual(controller.behavior, PetBehavior.INTERACTING)

    def test_dragging_interrupts_autonomous_behavior_until_release(self) -> None:
        controller = BehaviorController(random.Random(4), start_time=0.0)
        controller.begin_drag(1.0)

        self.assertFalse(controller.start_walking(1.1))
        self.assertEqual(controller.behavior, PetBehavior.IDLE)
        self.assertFalse(controller.should_start_walking(1.1))

        self.assertTrue(controller.handle_drag_release(2.0))
        self.assertEqual(controller.behavior, PetBehavior.CURIOUS)
        self.assertFalse(controller.should_start_walking(2.1))

    def test_future_productivity_event_interface_maps_typed_events(self) -> None:
        controller = BehaviorController(random.Random(1), start_time=0.0)

        self.assertTrue(
            controller.handle_event(
                PetEvent(PetEventType.PRODUCTIVITY_SESSION_STARTED),
                1.0,
            )
        )
        self.assertEqual(controller.behavior, PetBehavior.WORKING)

    def test_productivity_completion_and_break_events_map_to_existing_states(self) -> None:
        controller = BehaviorController(random.Random(2), start_time=0.0)
        controller.handle_event(
            PetEvent(PetEventType.PRODUCTIVITY_SESSION_STARTED),
            1.0,
        )

        self.assertTrue(
            controller.handle_event(
                PetEvent(PetEventType.PRODUCTIVITY_SESSION_COMPLETED),
                2.0,
            )
        )
        self.assertEqual(controller.behavior, PetBehavior.IDLE)
        self.assertTrue(
            controller.handle_event(
                PetEvent(PetEventType.BREAK_SUGGESTED),
                3.0,
            )
        )
        self.assertEqual(controller.behavior, PetBehavior.CURIOUS)

    def test_sleep_can_be_disabled_and_animation_frequency_can_be_off(self) -> None:
        controller = BehaviorController(
            random.Random(9),
            start_time=0.0,
            preferences=PetPreferences(
                sleep_enabled=False,
                animation_frequency=0,
            ),
        )

        self.assertEqual(
            controller.idle_behavior_weights(0.0),
            {PetBehavior.IDLE: 1},
        )
        self.assertNotIn(
            PetBehavior.SLEEPING,
            BehaviorController(
                random.Random(9),
                start_time=0.0,
                preferences=PetPreferences(sleep_enabled=False),
            ).idle_behavior_weights(0.0),
        )


if __name__ == "__main__":
    unittest.main()
