"""Integration tests for v0.2.0 dashboard pages (Overview, Learning, AI Coach, Inspector)."""

from __future__ import annotations

import os
import tempfile
import unittest
from datetime import UTC, date, datetime
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, QSettings, Signal
from PySide6.QtWidgets import QApplication, QLabel

from paws_ai.dashboard.data import DashboardData
from paws_ai.dashboard.goals import DailyGoalStore
from paws_ai.dashboard.window import DashboardWindow
from paws_ai.intelligence.models import InferenceStatus
from paws_ai.intelligence.providers.reliability import (
    BANNER_AI_RESTORED,
    BANNER_AI_UNAVAILABLE,
)
from paws_ai.monitoring.models import ActivityObservation
from paws_ai.storage.database import ActivityStore

TODAY = date(2026, 4, 20)


class _FakeIntelligence(QObject):
    runtime_status_changed = Signal(object)
    inference_status_changed = Signal(object)
    classification_completed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.runtime_status = None
        self.inference_status = None

    def update_preferences(self, _preferences: object) -> None:
        return None


class DashboardV2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "activity.sqlite3"
        self.store = ActivityStore(self.db_path)
        self.store.initialize()
        self.data = DashboardData(self.store)
        self.goals = DailyGoalStore(
            QSettings(str(Path(self._tmp.name) / "goals.ini"), QSettings.Format.IniFormat)
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _window(self, intelligence: _FakeIntelligence | None = None) -> DashboardWindow:
        return DashboardWindow(
            self.data,
            today_provider=lambda: TODAY,
            intelligence=intelligence,
            goal_store=self.goals,
            confirm=lambda _t, _m: True,
        )

    def _seed_observations(self, *, secret_ocr: str = "SECRET_OTP_777888") -> None:
        obs_list = [
            ActivityObservation(
                observed_at=datetime(2026, 4, 20, 9, 0, tzinfo=UTC),
                application="Edge",
                process_name="msedge.exe",
                window_title="Python Tutorial - YouTube",
                ocr_text=secret_ocr,
                activity_category="learning",
                confidence=0.92,
                duration_seconds=1200.0,
                secondary_category="educational_video",
                learning_mode="passive",
                topic="Python",
                classification_source="context",
                classification_reason="Educational video context detected.",
                classification_evidence=("domain=youtube.com", "signal=tutorial"),
            ),
            ActivityObservation(
                observed_at=datetime(2026, 4, 20, 9, 25, tzinfo=UTC),
                application="Code",
                process_name="Code.exe",
                window_title="main.py - PAWS AI",
                ocr_text=secret_ocr,
                activity_category="coding",
                confidence=0.95,
                duration_seconds=900.0,
                learning_mode="applied",
                topic="Python",
                classification_source="local_model",
                classification_reason="Active Python editing in IDE workspace.",
                classification_evidence=("ext=.py", "signal=source_code"),
            ),
            ActivityObservation(
                observed_at=datetime(2026, 4, 20, 9, 45, tzinfo=UTC),
                application="Edge",
                process_name="msedge.exe",
                window_title="Attention Is All You Need",
                ocr_text=secret_ocr,
                activity_category="research",
                confidence=0.9,
                duration_seconds=600.0,
                secondary_category="research_paper",
                learning_mode="research",
                topic="Transformers",
                classification_source="context",
                classification_reason="Research paper detected in browser.",
                classification_evidence=("domain=arxiv.org",),
            ),
        ]
        for obs in obs_list:
            self.store.add_observation(obs)

    def test_empty_state_learning_and_overview_breakdown(self) -> None:
        window = self._window()
        try:
            self.assertEqual(window._overview_page.ov_breakdown_labels["learning"].text(), "—")
            self.assertEqual(window._overview_page.ov_breakdown_labels["switches"].text(), "—")
            self.assertEqual(window._learning_page.learn_total.value_label.text(), "No data yet")
            self.assertEqual(window._learning_page.learn_timeline.rowCount(), 0)
            self.assertFalse(window._overview_page.ai_status_banner.isVisible())
        finally:
            window.close()

    def test_overview_breakdown_and_ai_fallback_restored_banners(self) -> None:
        self._seed_observations()
        intel = _FakeIntelligence()
        window = self._window(intelligence=intel)
        try:
            labels = window._overview_page.ov_breakdown_labels
            self.assertEqual(labels["learning"].text(), "45m")
            self.assertEqual(labels["research"].text(), "10m")
            self.assertEqual(labels["coding"].text(), "15m")
            self.assertEqual(labels["entertainment"].text(), "0m")

            intel.inference_status_changed.emit(
                InferenceStatus(
                    state="unavailable",
                    reason="Ollama offline",
                    model_name="qwen3:0.6b",
                    provider_available=False,
                    connection_state="offline",
                    banner_message=BANNER_AI_UNAVAILABLE,
                )
            )
            self.assertFalse(window._overview_page.ai_status_banner.isHidden())
            self.assertEqual(window._overview_page.ai_status_banner.text(), BANNER_AI_UNAVAILABLE)
            self.assertEqual(window._insights_page.ai_banner_label.text(), BANNER_AI_UNAVAILABLE)

            intel.inference_status_changed.emit(
                InferenceStatus(
                    state="ready",
                    reason="Connected",
                    model_name="qwen3:0.6b",
                    provider_available=True,
                    connection_state="connected",
                    banner_message=BANNER_AI_RESTORED,
                )
            )
            self.assertEqual(window._overview_page.ai_status_banner.text(), BANNER_AI_RESTORED)
            self.assertEqual(window._insights_page.ai_banner_label.text(), BANNER_AI_RESTORED)
        finally:
            window.close()

    def test_learning_page_and_ai_coach_sections(self) -> None:
        self._seed_observations()
        window = self._window()
        try:
            window._sidebar.setCurrentRow(6)
            self.assertEqual(window._stack.currentIndex(), 6)
            self.assertEqual(window._learning_page.learn_total.value_label.text(), "45m")
            self.assertEqual(window._learning_page.learn_timeline.rowCount(), 3)
            self.assertEqual(window._learning_page.learn_ratio.value_label.text(), "0.75x")
            self.assertEqual(
                window._learning_page.learn_consistency.value_label.text(), "1 / 7 days"
            )

            window._sidebar.setCurrentRow(2)
            all_labels = " ".join(lbl.text() for lbl in window._insights_page.findChildren(QLabel))
            self.assertIn("Daily Summary", all_labels)
            self.assertIn("Key Observations", all_labels)
            self.assertNotIn("Unknown led your active time", all_labels)
            self.assertNotIn("SECRET_OTP_777888", all_labels)
        finally:
            window.close()

    def test_activity_inspector_shows_reason_and_never_leaks_ocr(self) -> None:
        secret = "SUPER_SECRET_PASSWORD_12345"
        self._seed_observations(secret_ocr=secret)
        window = self._window()
        try:
            window._sidebar.setCurrentRow(1)
            table = window._activity_page.act_timeline
            self.assertEqual(table.columnCount(), 6)
            self.assertEqual(table.item(0, 5).text(), "Context")
            self.assertEqual(table.item(1, 5).text(), "Local AI")

            table.setCurrentCell(0, 0)
            self.assertIn("Learning", window._activity_page.detail_summary.text())
            self.assertIn("Educational Video", window._activity_page.detail_summary.text())
            self.assertIn("Source: Context", window._activity_page.detail_meta.text())
            self.assertIn("Learning Mode: Passive", window._activity_page.detail_meta.text())
            self.assertIn("Topic: Python", window._activity_page.detail_meta.text())
            self.assertIn(
                "Educational video context detected.",
                window._activity_page.detail_reason.text(),
            )
            self.assertIn("domain=youtube.com", window._activity_page.detail_evidence.text())

            # Zero OCR leak across inspector and table
            detail_blob = " ".join(
                (
                    window._activity_page.detail_summary.text(),
                    window._activity_page.detail_meta.text(),
                    window._activity_page.detail_reason.text(),
                    window._activity_page.detail_evidence.text(),
                )
            )
            self.assertNotIn(secret, detail_blob)
            self.assertNotIn("Python Tutorial - YouTube", detail_blob)

            # Theme switching across all 7 pages
            window.set_theme("dark")
            window.set_theme("light")
            for idx in range(window._sidebar.count()):
                window._sidebar.setCurrentRow(idx)
                self.app.processEvents()
        finally:
            window.close()


if __name__ == "__main__":
    unittest.main()
