import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QPoint, QPointF, QRect, Qt, Signal
from PySide6.QtGui import QGuiApplication, QMouseEvent
from PySide6.QtWidgets import QApplication, QWidget

from paws_ai.core.paths import pet_model_path
from paws_ai.pet.behavior import PetBehavior
from paws_ai.pet.events import PetEvent, PetEventType
from paws_ai.pet.preferences import PetPreferences
from paws_ai.pet.widget import PetWidget


class _StubModelView(QWidget):
    model_loaded = Signal()
    model_failed = Signal(str)

    def __init__(self, model_path: Path, parent: QWidget) -> None:
        super().__init__(parent)
        self.model_path = model_path
        self.poses: list[tuple[float, float, float, float]] = []
        self.behaviors: list[str] = []
        self.shutdown_called = False
        self.animation_enabled = False

    def set_pose(
        self,
        offset_x: float,
        offset_y: float,
        rotation_degrees: float,
        behavior: str = "idle",
        look_x: float = 0.0,
    ) -> None:
        self.poses.append((offset_x, offset_y, rotation_degrees, look_x))
        self.behaviors.append(behavior)

    def set_animation_enabled(self, enabled: bool) -> None:
        self.animation_enabled = enabled

    def shutdown(self) -> None:
        self.shutdown_called = True


class _FakeScreen:
    def __init__(self, bounds: QRect) -> None:
        self._bounds = bounds

    def geometry(self) -> QRect:
        return self._bounds

    def availableGeometry(self) -> QRect:
        return self._bounds


class PetWidgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.application = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.renderer_patch = patch(
            "paws_ai.pet.widget.PetModelView",
            _StubModelView,
        )
        self.renderer_patch.start()
        self.addCleanup(self.renderer_patch.stop)
        self.pet = PetWidget(85.0, 16)
        self.pet._movement_timer.stop()
        self.pet._animation_timer.stop()

    def tearDown(self) -> None:
        self.pet.close()
        self.pet.deleteLater()
        self.application.processEvents()

    def test_production_3d_pet_model_and_cc0_license_exist(self) -> None:
        model_path = pet_model_path()
        self.assertEqual(model_path.name, "cat.glb")
        self.assertTrue(model_path.is_file())
        self.assertGreater(model_path.stat().st_size, 10_000)
        with model_path.open("rb") as handle:
            self.assertEqual(handle.read(4), b"glTF")

        license_path = model_path.parent / "LICENSE.txt"
        self.assertTrue(license_path.is_file())
        license_text = license_path.read_text(encoding="utf-8")
        self.assertIn("CC0", license_text)

    def test_pet_widget_uses_3d_renderer_without_legacy_2d_asset(self) -> None:
        flags = self.pet.windowFlags()
        self.assertTrue(bool(flags & Qt.WindowType.FramelessWindowHint))
        self.assertTrue(bool(flags & Qt.WindowType.WindowStaysOnTopHint))
        self.assertTrue(self.pet.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground))
        self.assertEqual(self.pet._renderer.model_path, pet_model_path())
        self.assertEqual(self.pet._renderer.model_path.suffix.lower(), ".glb")
        self.assertNotIn("monkey_idle", str(self.pet._renderer.model_path))

    def test_widget_uses_the_copied_glb_and_renderer_fills_the_window(self) -> None:
        project_root = Path(__file__).resolve().parents[2]
        expected_model = project_root / "assets" / "pet" / "cat.glb"

        self.assertTrue(expected_model.is_file())
        self.assertEqual(self.pet._renderer.model_path, expected_model)
        self.assertEqual(self.pet._renderer.geometry(), self.pet.rect())

    def test_widget_forwards_behavior_pose_to_the_3d_renderer(self) -> None:
        initial_pose_count = len(self.pet._renderer.poses)
        self.pet._render_pose()

        self.assertEqual(len(self.pet._renderer.poses), initial_pose_count + 1)
        self.assertEqual(
            self.pet._renderer.behaviors[-1],
            self.pet._behavior_controller.behavior.value,
        )
        self.assertGreaterEqual(self.pet._renderer.poses[-1][3], -1.0)
        self.assertLessEqual(self.pet._renderer.poses[-1][3], 1.0)

    def test_productivity_events_reach_the_pet_renderer(self) -> None:
        self.assertTrue(
            self.pet.dispatch_pet_event(
                PetEvent(PetEventType.PRODUCTIVITY_SESSION_STARTED)
            )
        )
        self.assertEqual(self.pet._renderer.behaviors[-1], PetBehavior.WORKING.value)

        self.assertTrue(
            self.pet.dispatch_pet_event(PetEvent(PetEventType.GOAL_COMPLETED))
        )
        self.assertEqual(self.pet._renderer.behaviors[-1], PetBehavior.JUMPING.value)

    def test_dragging_blocks_productivity_events(self) -> None:
        self.pet._behavior_controller.begin_drag(time.monotonic())

        self.assertFalse(
            self.pet.dispatch_pet_event(PetEvent(PetEventType.GOAL_COMPLETED))
        )
        self.assertEqual(self.pet._behavior_controller.behavior, PetBehavior.IDLE)

    def test_renderer_animation_follows_widget_visibility(self) -> None:
        self.pet.show()
        self.application.processEvents()
        self.assertTrue(self.pet._renderer.animation_enabled)
        self.assertTrue(self.pet._animation_timer.isActive())

        self.pet.hide()
        self.application.processEvents()
        self.assertFalse(self.pet._renderer.animation_enabled)
        self.assertFalse(self.pet._animation_timer.isActive())

    def test_pet_window_is_frameless_and_always_on_top(self) -> None:
        flags = self.pet.windowFlags()

        self.assertTrue(flags & Qt.WindowType.FramelessWindowHint)
        self.assertTrue(flags & Qt.WindowType.WindowStaysOnTopHint)
        self.assertTrue(flags & Qt.WindowType.Tool)
        self.assertTrue(
            self.pet.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        )

    def test_renderer_passes_mouse_events_to_the_pet_for_dragging(self) -> None:
        self.assertTrue(
            self.pet._renderer.testAttribute(
                Qt.WidgetAttribute.WA_TransparentForMouseEvents
            )
        )

    def test_random_target_and_clamped_position_stay_on_a_screen(self) -> None:
        bounds = self.pet._current_screen_bounds()
        overhang = self.pet._edge_overhang()
        target = self.pet._choose_target()
        clamped = self.pet._clamp_position(QPoint(-10000, -10000))

        visible_target = QRect(
            target.x() + overhang.x(),
            target.y() + overhang.y(),
            self.pet.width() - 2 * overhang.x(),
            self.pet.height() - 2 * overhang.y(),
        )
        self.assertTrue(bounds.contains(visible_target))
        screen = QGuiApplication.screenAt(
            clamped + QPoint(self.pet.width() // 2, self.pet.height() // 2)
        )
        self.assertIsNotNone(screen)
        visible_clamped = QRect(
            clamped.x() + overhang.x(),
            clamped.y() + overhang.y(),
            self.pet.width() - 2 * overhang.x(),
            self.pet.height() - 2 * overhang.y(),
        )
        self.assertTrue(screen.geometry().contains(visible_clamped))

    def test_random_roaming_visits_screen_edges(self) -> None:
        bounds = self.pet._current_screen_bounds()
        overhang = self.pet._edge_overhang()
        min_x = bounds.left() - overhang.x()
        min_y = bounds.top() - overhang.y()
        bounds.right() - self.pet.width() + 1 + overhang.x()
        bounds.bottom() - self.pet.height() + 1 + overhang.y()

        with (
            patch("paws_ai.pet.widget.random.random", return_value=0.0),
            patch("paws_ai.pet.widget.random.choice", return_value="left"),
            patch("paws_ai.pet.widget.random.randint", return_value=min_y + 10),
        ):
            target = self.pet._choose_target()

        self.assertEqual(target, QPoint(min_x, min_y + 10))
        self.assertLess(target.x(), bounds.left())

    def test_random_targets_can_reach_monitor_edges(self) -> None:
        bounds = self.pet._current_screen_bounds()
        overhang = self.pet._edge_overhang()
        min_x = bounds.left() - overhang.x()
        max_y = bounds.bottom() - self.pet.height() + 1 + overhang.y()

        with (
            patch("paws_ai.pet.widget.random.random", return_value=1.0),
            patch(
                "paws_ai.pet.widget.random.randint",
                side_effect=(min_x, max_y),
            ),
        ):
            target = self.pet._choose_target()

        self.assertEqual(target, QPoint(min_x, max_y))

    def test_walking_speed_is_randomized_for_each_target(self) -> None:
        with patch("paws_ai.pet.widget.random.uniform", return_value=1.3):
            self.pet._start_wandering(time.monotonic())

        self.assertAlmostEqual(self.pet._walk_speed, self.pet._movement_speed * 1.3)

    def test_clamping_and_target_selection_support_negative_monitor_coordinates(self) -> None:
        primary = _FakeScreen(QRect(0, 0, 1920, 1080))
        secondary = _FakeScreen(QRect(-1280, 0, 1280, 1024))
        with patch(
            "paws_ai.pet.widget.QGuiApplication.screenAt",
            return_value=secondary,
        ):
            clamped = self.pet._clamp_position(QPoint(-2000, -100))
        overhang = self.pet._edge_overhang()
        self.assertEqual(clamped, QPoint(-1280 - overhang.x(), -overhang.y()))

        with (
            patch(
                "paws_ai.pet.widget.QGuiApplication.screenAt",
                return_value=None,
            ),
            patch(
                "paws_ai.pet.widget.QGuiApplication.screens",
                return_value=[primary, secondary],
            ),
        ):
            selected = self.pet._screen_for_center(QPoint(-1200, 500))
        self.assertIs(selected, secondary)

        with patch.object(
            self.pet,
            "_current_screen_bounds",
            return_value=secondary.availableGeometry(),
        ):
            target = self.pet._choose_target()
        overhang = self.pet._edge_overhang()
        visible_target = QRect(
            target.x() + overhang.x(),
            target.y() + overhang.y(),
            self.pet.width() - 2 * overhang.x(),
            self.pet.height() - 2 * overhang.y(),
        )
        self.assertTrue(secondary.geometry().contains(visible_target))

    def test_autonomous_step_moves_toward_target_inside_screen_bounds(self) -> None:
        starting_position = self.pet.pos()
        self.pet._target = starting_position + QPoint(-100, 0)
        now = time.monotonic()
        self.pet._last_motion_at = now - 0.1
        self.pet._behavior_controller.start_walking(now)

        self.pet._step()

        self.assertLess(self.pet.x(), starting_position.x())
        self.assertTrue(
            self.pet._current_screen_bounds().contains(
                QRect(self.pet.pos(), self.pet.size())
            )
        )

    def test_mouse_drag_is_clamped_and_autonomous_movement_resumes(self) -> None:
        starting_position = self.pet.pos()
        local_position = QPointF(10, 10)
        global_position = QPointF(starting_position.x() + 10, starting_position.y() + 10)
        press = QMouseEvent(
            QMouseEvent.Type.MouseButtonPress,
            local_position,
            global_position,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        self.pet.mousePressEvent(press)

        drag_delta = QPoint(-50, -40)
        move = QMouseEvent(
            QMouseEvent.Type.MouseMove,
            local_position + QPointF(drag_delta),
            global_position + QPointF(drag_delta),
            Qt.MouseButton.NoButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        self.pet.mouseMoveEvent(move)
        expected_position = self.pet._clamp_position(starting_position + drag_delta)
        self.assertEqual(self.pet.pos(), expected_position)

        release = QMouseEvent(
            QMouseEvent.Type.MouseButtonRelease,
            local_position + QPointF(drag_delta),
            global_position + QPointF(drag_delta),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
        self.pet.mouseReleaseEvent(release)

        self.assertIsNone(self.pet._drag_offset)
        self.assertNotEqual(self.pet._behavior_controller.behavior.value, "walking")
        self.assertFalse(
            self.pet._behavior_controller.should_start_walking(time.monotonic())
        )
        self.assertTrue(
            self.pet._behavior_controller.should_start_walking(
                time.monotonic() + 10
            )
        )

    def test_click_triggers_interaction_without_dragging(self) -> None:
        self.pet.apply_preferences(
            PetPreferences(interaction_sensitivity=100)
        )
        local_position = QPointF(10, 10)
        global_position = QPointF(self.pet.x() + 10, self.pet.y() + 10)
        press = QMouseEvent(
            QMouseEvent.Type.MouseButtonPress,
            local_position,
            global_position,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        release = QMouseEvent(
            QMouseEvent.Type.MouseButtonRelease,
            local_position,
            global_position,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
        self.pet.mousePressEvent(press)
        self.pet.mouseReleaseEvent(release)

        self.assertEqual(
            self.pet._behavior_controller.behavior.value,
            "interacting",
        )
        self.assertFalse(self.pet._drag_moved)

    def test_cursor_interaction_can_be_disabled(self) -> None:
        self.pet.apply_preferences(
            PetPreferences(cursor_interaction_enabled=False)
        )
        local_position = QPointF(10, 10)
        global_position = QPointF(self.pet.x() + 10, self.pet.y() + 10)
        press = QMouseEvent(
            QMouseEvent.Type.MouseButtonPress,
            local_position,
            global_position,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        release = QMouseEvent(
            QMouseEvent.Type.MouseButtonRelease,
            local_position,
            global_position,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
        self.pet.mousePressEvent(press)
        self.pet.mouseReleaseEvent(release)

        self.assertEqual(
            self.pet._behavior_controller.behavior.value,
            "idle",
        )

    def test_movement_pause_and_resume_update_behavior(self) -> None:
        self.pet.set_movement_enabled(False)
        self.assertEqual(self.pet._behavior_controller.behavior.value, "idle")

        self.pet.set_movement_enabled(True)
        self.assertEqual(self.pet._behavior_controller.behavior.value, "walking")

    def test_closing_pet_shuts_down_renderer(self) -> None:
        self.pet.close()

        self.assertTrue(self.pet._renderer.shutdown_called)


if __name__ == "__main__":
    unittest.main()
