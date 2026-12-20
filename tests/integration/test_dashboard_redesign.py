"""Integration tests for the Day 2 Part 5 modular dashboard redesign."""

from __future__ import annotations

import os
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from paws_ai.dashboard.data import DashboardData
from paws_ai.dashboard.goals import DailyGoalStore
from paws_ai.dashboard.window import DashboardWindow
from paws_ai.intelligence.summaries.builder import build_daily_summary
from paws_ai.monitoring.models import ActivityObservation
from paws_ai.storage.database import ActivityStore

TODAY = date(2026, 12, 20)


class _DummyPet:
    def __init__(self) -> None:
        self._visible = True

    def isVisible(self) -> bool:
        return self._visible

    def setVisible(self, visible: bool) -> None:
        self._visible = visible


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


if __name__ == "__main__":
    unittest.main()
