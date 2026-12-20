"""Integration tests for the Day 2 Part 5 modular dashboard redesign."""

from __future__ import annotations

import os
import tempfile
import unittest
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, QPoint, QPointF, QSettings, Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QWidget

from paws_ai.dashboard.data import DashboardData
from paws_ai.dashboard.goals import DailyGoalStore
from paws_ai.dashboard.window import DashboardWindow
from paws_ai.intelligence.summaries.builder import build_daily_summary
from paws_ai.monitoring.models import ActivityObservation
from paws_ai.pet.widget import PetWidget
from paws_ai.storage.database import ActivityStore

TODAY = date(2026, 12, 20)


class _DummyPet:
    def __init__(self) -> None:
        self._visible = True

    def isVisible(self) -> bool:
        return self._visible

    def setVisible(self, visible: bool) -> None:
        self._visible = visible


@dataclass(frozen=True)
class _FakeRuntimeStatus:
    available: bool
    version: str = ""


@dataclass(frozen=True)
class _FakeInferenceStatus:
    state: str
    reason: str = ""


class _FakeMonitoring(QObject):
    monitoring_changed = Signal(bool)

    def __init__(self) -> None:
        super().__init__()
        self._enabled = False
        self.toggle_calls: list[bool] = []

    @property
    def is_enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        self.toggle_calls.append(self._enabled)
        self.monitoring_changed.emit(self._enabled)


class _FakeIntelligence(QObject):
    runtime_status_changed = Signal(object)
    inference_status_changed = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.updated_prefs: list[object] = []

    def update_preferences(self, preferences: object) -> None:
        self.updated_prefs.append(preferences)


class _StubPetModelView(QWidget):
    model_loaded = Signal()
    model_failed = Signal(str)

    def __init__(self, model_path: Path, parent: QWidget) -> None:
        super().__init__(parent)
        self.model_path = model_path

    def set_pose(
        self,
        offset_x: float,
        offset_y: float,
        rotation_degrees: float,
        behavior: str = "idle",
        look_x: float = 0.0,
    ) -> None:
        del offset_x, offset_y, rotation_degrees, behavior, look_x

    def set_animation_enabled(self, enabled: bool) -> None:
        del enabled

    def shutdown(self) -> None:
        pass


class DashboardRedesignTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "activity.sqlite3"
        self.store = ActivityStore(self.db_path)
        self.store.initialize()
        self.data = DashboardData(self.store)
        self.ini = QSettings(str(Path(self._tmp.name) / "goals.ini"), QSettings.Format.IniFormat)
        self.goal_store = DailyGoalStore(self.ini)

    def tearDown(self) -> None:
        for widget in list(self.app.topLevelWidgets()):
            widget.close()
        self._tmp.cleanup()

    def _seed_week(self) -> None:
        tz = datetime.now().astimezone().tzinfo
        # Seed 3 historical summaries with a deliberate gap (missing days stay has_data=False).
        for offset, cat, secs in (
            (1, "coding", 5400.0),
            (2, "research", 3600.0),
            (4, "entertainment", 1800.0),
        ):
            day = TODAY - timedelta(days=offset)
            ts = datetime(day.year, day.month, day.day, 11, 0, tzinfo=tz)
            obs = ActivityObservation(
                observed_at=ts,
                application="Code.exe" if cat == "coding" else "browser.exe",
                process_name="Code.exe" if cat == "coding" else "browser.exe",
                window_title="SECRET_TITLE",
                ocr_text="TOP_SECRET_OCR_TEXT",
                activity_category=cat,
                confidence=0.9,
                duration_seconds=secs,
            )
            self.store.commit_daily_summary(
                build_daily_summary(day, [obs], ts + timedelta(hours=8))
            )

        # Live observations for TODAY including sensitive OCR text that MUST NOT leak.
        base = datetime(TODAY.year, TODAY.month, TODAY.day, 9, 30, tzinfo=tz)
        rows = (
            ("Code.exe", "coding", 0.92, 1800.0, False, "SECRET_OCR_NEVER_SHOWN"),
            ("browser.exe", "research", 0.85, 900.0, False, "DOCS_OCR_NEVER_SHOWN"),
            ("WindowsTerminal.exe", "unknown", 0.4, 300.0, True, None),
        )
        for idx, (app, cat, conf, dur, idle, ocr) in enumerate(rows):
            self.store.add_observation(
                ActivityObservation(
                    observed_at=base + timedelta(minutes=idx * 30),
                    application=app,
                    process_name=app,
                    window_title="PRIVATE_TITLE",
                    ocr_text=ocr,
                    activity_category=cat,
                    confidence=conf,
                    duration_seconds=dur,
                    is_idle=idle,
                )
            )

    def test_goal_store_persists_without_sqlite_changes(self) -> None:
        self.assertEqual(self.goal_store.focus_target_minutes(), 180)
        self.goal_store.set_focus_target_minutes(240)
        self.assertEqual(self.goal_store.focus_target_minutes(), 240)

        goal = self.goal_store.add_goal(
            "Finish dashboard layout", target_minutes=45, for_date=TODAY
        )
        loaded = self.goal_store.load_goals(for_date=TODAY)
        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0].title, "Finish dashboard layout")
        self.assertFalse(loaded[0].completed)

        toggled = self.goal_store.toggle_goal(goal.id)
        self.assertIsNotNone(toggled)
        assert toggled is not None
        self.assertTrue(toggled.completed)

        self.assertTrue(self.goal_store.remove_goal(goal.id))
        self.assertEqual(self.goal_store.load_goals(for_date=TODAY), [])
        # Database schema stays untouched at user_version 2.
        self.assertEqual(self.store.observation_count(), 0)

    def test_rich_view_models_hide_ocr_and_mark_missing_days(self) -> None:
        self._seed_week()
        rich = self.data.rich_timeline(TODAY)
        self.assertEqual(len(rich), 3)
        for entry in rich:
            self.assertNotIn("SECRET", entry.application)
            self.assertNotIn("SECRET", entry.category_label)

        apps = self.data.app_breakdown(TODAY)
        self.assertEqual(apps[0].application, "Code.exe")
        self.assertEqual(apps[0].productive_seconds, 1800.0)
        self.assertEqual(apps[1].application, "browser.exe")

        trend = self.data.seven_day_trend(TODAY)
        self.assertEqual(len(trend), 7)
        missing_count = sum(1 for pt in trend if not pt.has_data)
        self.assertEqual(missing_count, 3)

        snap = self.data.snapshot(TODAY)
        analytics = self.data.get_analytics_for_date(TODAY)
        focus = self.data.focus_session(TODAY, analytics)
        self.assertTrue(focus.has_data)
        self.assertTrue(focus.is_idle)

        insights = self.data.build_insights(snap, analytics, trend)
        self.assertTrue(any(item.basis in ("Measured", "Deterministic") for item in insights))

    def test_window_theme_goals_pet_toggle_calendar_and_compact_size(self) -> None:
        self._seed_week()
        pet = _DummyPet()
        window = DashboardWindow(
            self.data,
            today_provider=lambda: TODAY,
            pet=pet,
            goal_store=self.goal_store,
            confirm=lambda _t, _m: True,
        )
        try:
            # Verify light default & clean toggle to dark and back
            self.assertEqual(window._palette.name, "light")
            window.toggle_theme()
            self.assertEqual(window._palette.name, "dark")
            window.toggle_theme()
            self.assertEqual(window._palette.name, "light")

            # Verify zero OCR text leaks into timeline table
            for r in range(window._act_timeline.rowCount()):
                for c in range(window._act_timeline.columnCount()):
                    item = window._act_timeline.item(r, c)
                    if item is not None:
                        self.assertNotIn("OCR_NEVER_SHOWN", item.text())

            # Goals UI wiring
            window._on_goal_added("Write tests", 30)
            goals = self.goal_store.load_goals(for_date=TODAY)
            self.assertEqual(len(goals), 1)
            window._on_goal_toggled(goals[0].id)
            self.assertTrue(self.goal_store.load_goals(for_date=TODAY)[0].completed)

            # Pet visibility toggle
            self.assertTrue(pet.isVisible())
            window._nav_rail.pet_toggle_btn.click()
            self.assertFalse(pet.isVisible())

            # Compact window resize works cleanly
            window.resize(920, 620)
            self.app.processEvents()
            self.assertEqual(window._sidebar.count(), 6)

            # Date selection switches selected date without crashing
            prev_day = TODAY - timedelta(days=1)
            window._overview_page.date_selected.emit(prev_day)
            self.assertEqual(window._selected_date, prev_day)
        finally:
            window.close()

    def test_empty_db_never_shows_zero_score_or_fake_insights(self) -> None:
        window = DashboardWindow(
            self.data,
            today_provider=lambda: TODAY,
            goal_store=self.goal_store,
            confirm=lambda _t, _m: True,
        )
        try:
            self.assertEqual(window._overview_page.hero_card._score_pill.text(), "No data yet")
            self.assertEqual(window._overview_page.trend_chart.points()[0].has_data, False)
            self.assertEqual(window._latest_insights, [])
            self.assertEqual(window._ov_active.value_label.text(), "No data yet")
        finally:
            window.close()

    def test_goals_persist_across_restarts_completion_deletion_and_invalid_inputs(self) -> None:
        ini_path = Path(self._tmp.name) / "restart_goals.ini"
        first_store = DailyGoalStore(QSettings(str(ini_path), QSettings.Format.IniFormat))
        first_store.set_focus_target_minutes(5)  # below minimum 15 -> clamped
        self.assertEqual(first_store.focus_target_minutes(), 15)
        first_store.set_focus_target_minutes(9999)  # above max 720 -> clamped
        self.assertEqual(first_store.focus_target_minutes(), 720)
        first_store.set_focus_target_minutes(210)

        with self.assertRaises(ValueError):
            first_store.add_goal("   ", target_minutes=30, for_date=TODAY)

        goal = first_store.add_goal("Verify restart persistence", target_minutes=45, for_date=TODAY)
        first_store.toggle_goal(goal.id)

        # Simulate app restart with a brand-new DailyGoalStore instance reading the same file.
        restarted_store = DailyGoalStore(QSettings(str(ini_path), QSettings.Format.IniFormat))
        self.assertEqual(restarted_store.focus_target_minutes(), 210)
        loaded = restarted_store.load_goals(for_date=TODAY)
        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0].id, goal.id)
        self.assertTrue(loaded[0].completed)

        self.assertTrue(restarted_store.remove_goal(goal.id))
        self.assertFalse(restarted_store.remove_goal("nonexistent-id"))
        final_store = DailyGoalStore(QSettings(str(ini_path), QSettings.Format.IniFormat))
        self.assertEqual(final_store.load_goals(for_date=TODAY), [])

    def test_ai_disabled_and_provider_unavailable_status_accuracy(self) -> None:
        intelligence = _FakeIntelligence()
        window = DashboardWindow(
            self.data,
            today_provider=lambda: TODAY,
            intelligence=intelligence,
            goal_store=self.goal_store,
            confirm=lambda _t, _m: True,
        )
        try:
            intelligence.runtime_status_changed.emit(_FakeRuntimeStatus(available=False))
            intelligence.inference_status_changed.emit(
                _FakeInferenceStatus(state="disabled", reason="Local AI turned off by user")
            )
            self.assertEqual(window._header.ai_pill.label.text(), "Rules Only")
            self.assertEqual(window._ai_status_badge.text(), "Unavailable")
            self.assertIn("disabled", window._ai_inference_status.text())
            self.assertEqual(window._latest_insights, [])

            intelligence.inference_status_changed.emit(
                _FakeInferenceStatus(state="unavailable", reason="Endpoint unreachable")
            )
            self.assertEqual(window._header.ai_pill.label.text(), "Unavailable")
            self.assertIn("Endpoint unreachable", window._ai_inference_status.text())

            intelligence.runtime_status_changed.emit(
                _FakeRuntimeStatus(available=True, version="0.33.3")
            )
            intelligence.inference_status_changed.emit(
                _FakeInferenceStatus(state="ready", reason="Connected")
            )
            self.assertEqual(window._header.ai_pill.label.text(), "AI Ready")
            self.assertEqual(window._ai_status_badge.text(), "Ready")
        finally:
            window.close()

    def test_repeated_monitoring_toggle_and_navigation_keeps_db_off_gui_thread(self) -> None:
        self._seed_week()
        monitoring = _FakeMonitoring()
        window = DashboardWindow(
            self.data,
            today_provider=lambda: TODAY,
            monitoring=monitoring,
            goal_store=self.goal_store,
            confirm=lambda _t, _m: True,
        )
        try:
            with (
                patch.object(
                    self.store,
                    "observations_for_date",
                    side_effect=AssertionError("GUI thread must not read observations directly"),
                ),
                patch.object(
                    self.store,
                    "get_summary",
                    side_effect=AssertionError("GUI thread must not read summaries directly"),
                ),
                patch.object(
                    window._worker_manager,
                    "refresh_snapshot",
                ) as refresh_spy,
            ):
                for _ in range(3):
                    window._toggle_monitoring_from_header()
                    self.assertTrue(monitoring.is_enabled)
                    for row in range(window._sidebar.count()):
                        window._sidebar.setCurrentRow(row)
                    window._toggle_monitoring_from_header()
                    self.assertFalse(monitoring.is_enabled)
                self.assertEqual(refresh_spy.call_count, 6)
        finally:
            window.close()

    def test_pet_widget_dragging_visibility_and_dashboard_navigation_coexist(self) -> None:
        with patch("paws_ai.pet.widget.PetModelView", _StubPetModelView):
            pet = PetWidget(85.0, 16)
            pet._movement_timer.stop()
            pet._animation_timer.stop()
            window = DashboardWindow(
                self.data,
                today_provider=lambda: TODAY,
                pet=pet,
                goal_store=self.goal_store,
                confirm=lambda _t, _m: True,
            )
            try:
                pet.show()
                start_pos = pet.pos()
                press = QMouseEvent(
                    QMouseEvent.Type.MouseButtonPress,
                    QPointF(20, 20),
                    QPointF(start_pos.x() + 20, start_pos.y() + 20),
                    Qt.MouseButton.LeftButton,
                    Qt.MouseButton.LeftButton,
                    Qt.KeyboardModifier.NoModifier,
                )
                move = QMouseEvent(
                    QMouseEvent.Type.MouseMove,
                    QPointF(20, 20),
                    QPointF(start_pos.x() + 80, start_pos.y() + 50),
                    Qt.MouseButton.LeftButton,
                    Qt.MouseButton.LeftButton,
                    Qt.KeyboardModifier.NoModifier,
                )
                release = QMouseEvent(
                    QMouseEvent.Type.MouseButtonRelease,
                    QPointF(20, 20),
                    QPointF(start_pos.x() + 80, start_pos.y() + 50),
                    Qt.MouseButton.LeftButton,
                    Qt.MouseButton.NoButton,
                    Qt.KeyboardModifier.NoModifier,
                )
                pet.mousePressEvent(press)
                pet.mouseMoveEvent(move)
                pet.mouseReleaseEvent(release)
                self.assertIsInstance(pet.pos(), QPoint)

                for row in range(window._sidebar.count()):
                    window._sidebar.setCurrentRow(row)
                self.assertEqual(window._stack.currentIndex(), window._sidebar.count() - 1)

                self.assertTrue(pet.isVisible())
                window._nav_rail.pet_toggle_btn.click()
                self.assertFalse(pet.isVisible())
                window._nav_rail.pet_toggle_btn.click()
                self.assertTrue(pet.isVisible())
            finally:
                window.close()
                pet.close()
                pet.deleteLater()
                self.app.processEvents()

    def test_responsive_overview_layout_across_target_resolutions(self) -> None:
        self._seed_week()
        intelligence = _FakeIntelligence()
        window = DashboardWindow(
            self.data,
            today_provider=lambda: TODAY,
            intelligence=intelligence,
            goal_store=self.goal_store,
            confirm=lambda _t, _m: True,
        )
        try:
            intelligence.runtime_status_changed.emit(_FakeRuntimeStatus(available=False))
            window.show()

            window.resize(1440, 900)
            for _ in range(3):
                self.app.processEvents()
            self.assertFalse(window._overview_page.is_compact_layout)
            self.assertEqual(window._header.ai_pill.label.text(), "Unavailable")
            self.assertTrue(window._overview_page.calendar_card.isVisible())

            window.resize(1280, 800)
            for _ in range(3):
                self.app.processEvents()
            self.assertFalse(window._overview_page.is_compact_layout)
            self.assertTrue(window._overview_page.calendar_card.isVisible())

            window.resize(1024, 680)
            for _ in range(3):
                self.app.processEvents()
            self.assertTrue(window._overview_page.is_compact_layout)
            self.assertTrue(window._overview_page.calendar_card.isVisible())
            self.assertEqual(window._header.ai_pill.label.text(), "Unavailable")
        finally:
            window.close()


if __name__ == "__main__":
    unittest.main()
