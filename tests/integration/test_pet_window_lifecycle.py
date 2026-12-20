"""Regression tests for PetWidget, PetModelView, DashboardWindow, and shutdown lifecycle."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings, Qt, Signal
from PySide6.QtWidgets import QApplication, QWidget

from paws_ai.app.bootstrap import SingleInstanceGuard
from paws_ai.app.hotkeys import GlobalHotkeys
from paws_ai.core.config import Settings
from paws_ai.dashboard.data import DashboardData
from paws_ai.dashboard.goals import DailyGoalStore
from paws_ai.dashboard.window import DashboardWindow
from paws_ai.pet.rendering.renderer import PetModelView
from paws_ai.pet.widget import PetWidget
from paws_ai.storage.database import ActivityStore


class _StubModelView(QWidget):
    model_loaded = Signal()
    model_failed = Signal(str)

    instances: list[_StubModelView] = []

    def __init__(self, model_path: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.model_path = model_path
        self.is_model_loaded = False
        self.is_failed = False
        self.last_error = ""
        self.shutdown_called = False
        self.animation_enabled = False
        _StubModelView.instances.append(self)

    def set_pose(
        self,
        _offset_x: float,
        _offset_y: float,
        _rotation_degrees: float,
        _behavior: str = "idle",
        _look_x: float = 0.0,
    ) -> None:
        return None

    def set_animation_enabled(self, enabled: bool) -> None:
        self.animation_enabled = enabled

    def shutdown(self) -> None:
        self.shutdown_called = True

    def finish_loading(self) -> None:
        self.is_model_loaded = True
        self.model_loaded.emit()

    def fail_loading(self, message: str) -> None:
        self.is_failed = True
        self.last_error = message
        self.model_failed.emit(message)


class PetWindowLifecycleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        _StubModelView.instances = []
        self._renderer_patch = patch("paws_ai.pet.widget.PetModelView", _StubModelView)
        self._renderer_patch.start()
        self.addCleanup(self._renderer_patch.stop)
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)

    def _make_pet(self) -> PetWidget:
        pet = PetWidget(85.0, 16)
        self.addCleanup(lambda: (pet.close(), pet.deleteLater()))
        return pet

    # 1. Pet window creation
    def test_pet_window_creation_flags_title_and_hidden_by_default(self) -> None:
        pet = self._make_pet()
        flags = pet.windowFlags()
        self.assertEqual(pet.windowTitle(), "PAWS AI 3D Pet")
        self.assertTrue(bool(flags & Qt.WindowType.FramelessWindowHint))
        self.assertTrue(bool(flags & Qt.WindowType.WindowStaysOnTopHint))
        self.assertTrue(bool(flags & Qt.WindowType.Tool))
        self.assertTrue(pet.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground))
        self.assertFalse(pet.isVisible())
        self.assertFalse(pet.desired_visible)
        self.assertTrue(pet.is_renderer_healthy)

    # 2. Renderer initialization (waits until model_loaded, respects hide before load)
    def test_request_show_when_ready_waits_for_model_loaded_and_respects_hide(self) -> None:
        pet = self._make_pet()
        stub = _StubModelView.instances[-1]

        self.assertTrue(pet.request_show_when_ready())
        self.assertFalse(pet.isVisible(), "Pet must not show an empty loading popup")
        self.assertTrue(pet.desired_visible)

        # Hide before model finishes loading -> late model_loaded must NOT re-show
        pet.setVisible(False)
        stub.finish_loading()
        self.app.processEvents()
        self.assertFalse(pet.isVisible())

        # Now request show when ready -> model is already loaded, shows immediately
        self.assertTrue(pet.request_show_when_ready())
        self.assertTrue(pet.isVisible())

    def test_request_show_when_ready_displays_after_model_loaded(self) -> None:
        pet = self._make_pet()
        stub = _StubModelView.instances[-1]

        pet.request_show_when_ready()
        self.assertFalse(pet.isVisible())

        stub.finish_loading()
        self.app.processEvents()
        self.assertTrue(pet.isVisible())

    # 3. Pet visibility toggling & close-then-reopen recreates renderer (no empty 0-alpha popup)
    def test_toggle_visibility_and_close_then_reopen_recreates_renderer(self) -> None:
        pet = self._make_pet()
        first_stub = _StubModelView.instances[-1]
        first_stub.finish_loading()

        self.assertTrue(pet.toggle_visibility())
        self.assertTrue(pet.isVisible())
        self.assertFalse(pet.toggle_visibility())
        self.assertFalse(pet.isVisible())

        # Close shuts down renderer and stops BOTH timers
        pet.close()
        self.assertTrue(first_stub.shutdown_called)
        self.assertFalse(pet._movement_timer.isActive())
        self.assertFalse(pet._animation_timer.isActive())
        self.assertFalse(pet.is_renderer_healthy)

        # Re-toggle after close MUST recreate renderer and stay hidden until new model_loaded
        self.assertTrue(pet.toggle_visibility())
        self.assertEqual(len(_StubModelView.instances), 2)
        second_stub = _StubModelView.instances[-1]
        self.assertIsNot(second_stub, first_stub)
        self.assertFalse(pet.isVisible(), "Must not show empty popup before new renderer loads")

        second_stub.finish_loading()
        self.app.processEvents()
        self.assertTrue(pet.isVisible())
        self.assertTrue(pet.is_renderer_healthy)

    # 4. Duplicate window prevention
    def test_single_instance_guard_blocks_duplicate_launch(self) -> None:
        mutex_name = f"Local\\PAWS_AI_TestMutex_{os.getpid()}"
        first = SingleInstanceGuard(mutex_name)
        second = SingleInstanceGuard(mutex_name)
        try:
            self.assertTrue(first.acquire())
            self.assertFalse(second.acquire())
        finally:
            first.release()
        self.assertTrue(second.acquire())
        second.release()

    # 5. Renderer failure handling (model_failed, crash, timeout)
    def test_renderer_failure_hides_pet_and_prevents_empty_popup(self) -> None:
        pet = self._make_pet()
        stub = _StubModelView.instances[-1]
        errors: list[str] = []
        pet.renderer_failed.connect(errors.append)

        stub.finish_loading()
        pet.request_show_when_ready()
        self.assertTrue(pet.isVisible())

        stub.fail_loading("WebGL context lost")
        self.app.processEvents()
        self.assertFalse(pet.isVisible())
        self.assertFalse(pet.is_renderer_healthy)
        self.assertEqual(pet.last_renderer_error, "WebGL context lost")
        self.assertEqual(errors, ["WebGL context lost"])

        # Subsequent show attempts refuse to display broken empty popup
        self.assertFalse(pet.request_show_when_ready())
        self.assertFalse(pet.isVisible())
        pet.setVisible(True)
        self.assertFalse(pet.isVisible())

    def test_renderer_process_termination_and_load_timeout_emit_failure(self) -> None:
        emitted: list[str] = []
        view = SimpleNamespace(
            _server_stopped=False,
            _model_loaded=False,
            _failure_reported=False,
            _last_error="",
            _status_timer=SimpleNamespace(stop=Mock()),
            _load_timeout_timer=SimpleNamespace(stop=Mock()),
            model_failed=SimpleNamespace(emit=emitted.append),
        )
        view._fail = lambda msg: PetModelView._fail(view, msg)

        PetModelView._on_load_timeout(view)
        self.assertTrue(view._failure_reported)
        self.assertIn("timed out", emitted[0])

        emitted2: list[str] = []
        view2 = SimpleNamespace(
            _server_stopped=False,
            _model_loaded=False,
            _failure_reported=False,
            _last_error="",
            _status_timer=SimpleNamespace(stop=Mock()),
            _load_timeout_timer=SimpleNamespace(stop=Mock()),
            model_failed=SimpleNamespace(emit=emitted2.append),
        )
        view2._fail = lambda msg: PetModelView._fail(view2, msg)
        PetModelView._on_render_process_terminated(view2, object(), 139)
        self.assertTrue(view2._failure_reported)
        self.assertIn("terminated", emitted2[0])

    # 6. Window cleanup
    def test_close_stops_both_timers_and_shuts_down_renderer(self) -> None:
        pet = self._make_pet()
        stub = _StubModelView.instances[-1]
        stub.finish_loading()
        pet.request_show_when_ready()
        self.assertTrue(pet._movement_timer.isActive())
        self.assertTrue(pet._animation_timer.isActive())

        pet.close()
        self.assertFalse(pet._movement_timer.isActive())
        self.assertFalse(pet._animation_timer.isActive())
        self.assertTrue(stub.shutdown_called)

    # 7 & 8. Dashboard visibility independence & application shutdown
    def test_dashboard_and_pet_visibility_are_independent_and_cleanly_closed(self) -> None:
        pet = self._make_pet()
        stub = _StubModelView.instances[-1]
        stub.finish_loading()
        pet.request_show_when_ready()

        store = ActivityStore(Path(self._tmp.name) / "activity.sqlite3")
        store.initialize()
        goals = DailyGoalStore(
            QSettings(str(Path(self._tmp.name) / "goals.ini"), QSettings.Format.IniFormat)
        )
        dash = DashboardWindow(
            DashboardData(store),
            pet=pet,
            goal_store=goals,
            confirm=lambda _t, _m: True,
        )
        dash.show()
        self.app.processEvents()

        try:
            self.assertTrue(pet.isVisible())
            self.assertTrue(dash.isVisible())

            # Hiding pet via dashboard toggle leaves dashboard visible
            dash._toggle_pet_visibility()
            self.assertFalse(pet.isVisible())
            self.assertTrue(dash.isVisible())

            # Closing pet leaves dashboard open and running
            pet.close()
            self.assertFalse(pet.isVisible())
            self.assertTrue(dash.isVisible())

            # Closing dashboard leaves pet unaffected when pet is visible
            pet.toggle_visibility()
            _StubModelView.instances[-1].finish_loading()
            self.app.processEvents()
            self.assertTrue(pet.isVisible())
            dash.close()
            self.assertFalse(dash.isVisible())
            self.assertTrue(pet.isVisible())
        finally:
            dash.close()
            pet.close()

    # 9. Keyboard shortcut behavior
    def test_global_hotkeys_toggle_pet_without_affecting_dashboard(self) -> None:
        pet = self._make_pet()
        stub = _StubModelView.instances[-1]
        stub.finish_loading()
        pet.request_show_when_ready()

        quit_calls: list[bool] = []
        with patch("paws_ai.app.hotkeys.keyboard.GlobalHotKeys"):
            hotkeys = GlobalHotkeys(Settings())
        hotkeys.connect(
            toggle_callback=pet.toggle_visibility,
            quit_callback=lambda: quit_calls.append(True),
        )

        hotkeys._signals.toggle_requested.emit()
        self.app.processEvents()
        self.assertFalse(pet.isVisible())

        hotkeys._signals.toggle_requested.emit()
        self.app.processEvents()
        self.assertTrue(pet.isVisible())

        hotkeys._signals.quit_requested.emit()
        self.app.processEvents()
        self.assertEqual(quit_calls, [True])


if __name__ == "__main__":
    unittest.main()
