import os
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from paws_ai.dashboard.data import DashboardData
from paws_ai.dashboard.window import DashboardWindow, format_duration
from paws_ai.monitoring.database import ActivityStore, build_daily_summary
from paws_ai.monitoring.models import ActivityObservation

TODAY = date(2026, 12, 16)


class _FakeMonitoring:
    def __init__(self) -> None:
        self.is_enabled = False
        self.calls: list[bool] = []

    def set_enabled(self, enabled: bool) -> None:
        self.calls.append(enabled)
        self.is_enabled = enabled

    class _Signal:
        def connect(self, _callback) -> None:
            pass

    monitoring_changed = _Signal()


class DashboardWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "activity.sqlite3"
        self.store = ActivityStore(self.path)
        self.store.initialize()
        self.data = DashboardData(self.store)

    def tearDown(self) -> None:
        for window in list(self.app.topLevelWidgets()):
            window.close()
        self._tmp.cleanup()

    def _window(self, confirm=lambda title, text: True, monitoring=None) -> DashboardWindow:
        return DashboardWindow(
            self.data,
            today_provider=lambda: TODAY,
            monitoring=monitoring,
            confirm=confirm,
        )

    def test_six_sections_are_present_in_order(self) -> None:
        window = self._window()
        names = [window._sidebar.item(i).text() for i in range(window._sidebar.count())]
        self.assertEqual(
            names,
            ["Overview", "Activity", "AI Insights", "Memory", "Pet Studio", "Privacy"],
        )
        window.close()

    def test_empty_database_shows_no_fabricated_totals(self) -> None:
        window = self._window()
        self.assertEqual(window._ov_active.value_label.text(), "No data yet")
        self.assertEqual(window._ov_summary.value_label.text(), "None yet")
        self.assertEqual(window._act_timeline.rowCount(), 0)
        window.close()

    def test_monitoring_is_off_by_default_in_overview_and_privacy(self) -> None:
        monitoring = _FakeMonitoring()
        window = self._window(monitoring=monitoring)
        self.assertEqual(window._ov_monitoring.value_label.text(), "Off")
        self.assertFalse(window._priv_monitoring.isChecked())
        self.assertEqual(monitoring.calls, [])
        window.close()

    def test_enabling_monitoring_requires_confirmation(self) -> None:
        monitoring = _FakeMonitoring()
        window = self._window(confirm=lambda t, x: False, monitoring=monitoring)
        window._priv_monitoring.setChecked(True)
        self.assertEqual(monitoring.calls, [], "monitoring started without consent")
        self.assertFalse(window._priv_monitoring.isChecked())
        window.close()

    def test_enabling_monitoring_after_confirmation_calls_service(self) -> None:
        monitoring = _FakeMonitoring()
        window = self._window(confirm=lambda t, x: True, monitoring=monitoring)
        window._priv_monitoring.setChecked(True)
        self.assertEqual(monitoring.calls, [True])
        window.close()

    def test_delete_is_cancelled_without_confirmation(self) -> None:
        self._seed_summary()
        window = self._window(confirm=lambda t, x: False)
        window._delete_all_data()
        self.assertEqual(self.store.get_summary(TODAY) is not None, True)
        self.assertIn("No data was removed", window._priv_status.text())
        window.close()

    def test_confirmed_delete_removes_stored_summaries(self) -> None:
        self._seed_summary()
        window = self._window(confirm=lambda t, x: True)
        window._delete_all_data()
        self.assertIsNone(self.store.get_summary(TODAY))
        self.assertIn("Deleted", window._priv_status.text())
        window.close()

    def test_stored_ai_summary_appears_in_ai_insights(self) -> None:
        payload_summary = build_daily_summary(
            TODAY, [], datetime(2026, 12, 16, 23, 0, tzinfo=timezone.utc)
        )
        self.store.commit_daily_summary(
            type(payload_summary)(
                summary_date=payload_summary.summary_date,
                generated_at=payload_summary.generated_at,
                total_active_usage_seconds=0.0,
                total_idle_seconds=0.0,
                category_durations_seconds={},
                observation_count=0,
                payload=dict(
                    payload_summary.payload,
                    ai_summary_status="generated",
                    ai_summary_model="qwen3:8b",
                    improvement_suggestions=["Take a break"],
                ),
            )
        )
        window = self._window()
        texts = [window._ai_list.item(i).text() for i in range(window._ai_list.count())]
        self.assertTrue(any("generated" in text and "qwen3:8b" in text for text in texts))
        self.assertTrue(any("Take a break" in text for text in texts))
        window.close()

    def test_format_duration(self) -> None:
        self.assertEqual(format_duration(0), "0m")
        self.assertEqual(format_duration(125), "2m")
        self.assertEqual(format_duration(3725), "1h 02m")

    def test_activity_charts_use_real_stored_values_and_no_bars_when_empty(self) -> None:
        empty = self._window()
        self.assertEqual(empty._act_category_chart.rows(), [])
        self.assertEqual(empty._act_daily_chart.days(), [])
        empty.close()

        summary = build_daily_summary(TODAY, [], datetime(2026, 12, 16, 23, 0, tzinfo=timezone.utc))
        self.store.commit_daily_summary(
            type(summary)(
                summary_date=summary.summary_date,
                generated_at=summary.generated_at,
                total_active_usage_seconds=5400.0,
                total_idle_seconds=60.0,
                category_durations_seconds={"coding": 3600.0, "research": 1800.0, "idle-gap": 0.0},
                observation_count=0,
                payload=dict(
                    summary.payload,
                    total_active_computer_usage_seconds=5400.0,
                    category_durations_seconds={
                        "coding": 3600.0, "research": 1800.0, "idle-gap": 0.0,
                    },
                ),
            )
        )
        window = self._window()
        self.assertEqual(
            window._act_category_chart.rows(),
            [("coding", 3600.0), ("research", 1800.0)],
            "zero-value categories must not be drawn as bars",
        )
        self.assertEqual(window._act_daily_chart.days(), [("12-16", 5400.0)])
        window.close()

    def _seed_summary(self) -> None:
        summary = build_daily_summary(
            TODAY, [], datetime(2026, 12, 16, 23, 0, tzinfo=timezone.utc)
        )
        self.store.commit_daily_summary(summary)


if __name__ == "__main__":
    unittest.main()
