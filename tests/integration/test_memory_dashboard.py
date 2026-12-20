"""Integration tests for opt-in semantic memory controls on the dashboard Memory page."""

from __future__ import annotations

import os
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from paws_ai.dashboard.data import DashboardData
from paws_ai.dashboard.window import DashboardWindow
from paws_ai.intelligence.analytics.engine import compute_daily_analytics
from paws_ai.intelligence.memory import SemanticMemoryService
from paws_ai.intelligence.settings import LocalAISettings
from paws_ai.intelligence.settings_store import LocalAISettingsStore
from paws_ai.intelligence.summaries.builder import build_daily_summary
from paws_ai.monitoring.models import ActivityObservation
from paws_ai.storage.database import ActivityStore

TODAY = date(2026, 12, 20)


class MemoryDashboardIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = ActivityStore(Path(self._tmp.name) / "activity.sqlite3")
        self.store.initialize()
        self.settings_store = LocalAISettingsStore(
            QSettings(str(Path(self._tmp.name) / "ai.ini"), QSettings.Format.IniFormat)
        )
        self.memory_service = SemanticMemoryService(
            self.store,
            get_preferences=self.settings_store.load,
            provider_manager=None,
        )
        self.data = DashboardData(self.store, memory_service=self.memory_service)

    def tearDown(self) -> None:
        self.memory_service.shutdown()
        for widget in list(self.app.topLevelWidgets()):
            widget.close()
        self._tmp.cleanup()

    def _seed_day(self, day: date) -> None:
        obs = [
            ActivityObservation(
                observed_at=datetime(day.year, day.month, day.day, 10, 0, tzinfo=UTC),
                application="Code.exe",
                process_name="Code.exe",
                window_title="SECRET_TITLE",
                ocr_text="SECRET_OCR",
                activity_category="coding",
                confidence=0.9,
                duration_seconds=3600.0,
            )
        ]
        analytics = compute_daily_analytics(day, obs)
        summary = build_daily_summary(
            day, obs, datetime(day.year, day.month, day.day, 20, 0, tzinfo=UTC), analytics=analytics
        )
        self.store.commit_daily_summary(summary)
        self.memory_service.ingest_daily_summary(summary, analytics=analytics)

    def test_memory_page_opt_in_default_off_toggle_inspect_and_delete(self) -> None:
        window = DashboardWindow(
            self.data,
            today_provider=lambda: TODAY,
            memory_service=self.memory_service,
            intelligence_store=self.settings_store,
            confirm=lambda _t, _m: True,
        )
        try:
            page = window._memory_page
            self.assertFalse(page.sem_enabled_checkbox.isChecked())
            self.assertIn("Disabled", page.sem_status_label.text())
            self.assertEqual(page.sem_table.rowCount(), 0)

            # Toggle opt-in ON via UI checkbox
            page.sem_enabled_checkbox.setChecked(True)
            self.assertTrue(self.settings_store.load().semantic_memory_enabled)

            # Seed summary + derived memories and reload
            self._seed_day(TODAY - timedelta(days=1))
            window._load_sync(TODAY)
            self.assertGreater(page.sem_table.rowCount(), 0)
            self.assertIn("Enabled", page.sem_status_label.text())
            self.assertIn("keyword fallback", page.sem_provider_label.text())

            # Zero OCR leakage in displayed derived summaries
            for row in range(page.sem_table.rowCount()):
                item = page.sem_table.item(row, 2)
                assert item is not None
                self.assertNotIn("SECRET_OCR", item.text())

            # Delete one individual memory
            before = page.sem_table.rowCount()
            page.sem_table.setCurrentCell(0, 0)
            page.sem_delete_btn.click()
            self.assertEqual(page.sem_table.rowCount(), before - 1)

            # Clear all memories
            page.sem_clear_btn.click()
            self.assertEqual(page.sem_table.rowCount(), 0)
            self.assertEqual(self.memory_service.repository.count_memories(), (0, 0))
        finally:
            window.close()

    def test_memory_insights_appear_only_when_enabled_with_memory_basis(self) -> None:
        # Enable, ingest yesterday, and seed today's observation
        self.settings_store.save(
            LocalAISettings(semantic_memory_enabled=True, provider_id="ollama")
        )
        self._seed_day(TODAY - timedelta(days=1))
        self.store.add_observation(
            ActivityObservation(
                observed_at=datetime(TODAY.year, TODAY.month, TODAY.day, 9, 0, tzinfo=UTC),
                application="Code.exe",
                process_name="Code.exe",
                window_title="Work",
                ocr_text=None,
                activity_category="coding",
                confidence=0.95,
                duration_seconds=1800.0,
            )
        )
        snap = self.data.snapshot(TODAY)
        analytics = self.data.get_analytics_for_date(TODAY)
        trend = self.data.seven_day_trend(TODAY)
        insights = self.data.build_insights(snap, analytics, trend)
        self.assertTrue(any(item.basis == "Memory" for item in insights))

        # Disable memory -> Memory insights disappear immediately
        self.settings_store.save(
            LocalAISettings(semantic_memory_enabled=False, provider_id="ollama")
        )
        insights_off = self.data.build_insights(snap, analytics, trend)
        self.assertFalse(any(item.basis == "Memory" for item in insights_off))


if __name__ == "__main__":
    unittest.main()
