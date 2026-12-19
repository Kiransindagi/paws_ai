import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

from paws_ai.dashboard.data import DashboardData
from paws_ai.monitoring.database import ActivityStore, build_daily_summary
from paws_ai.monitoring.models import ActivityObservation


class DashboardDataTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "activity.sqlite3"
        self.store = ActivityStore(self.path)
        self.store.initialize()
        self.data = DashboardData(self.store)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_empty_database_reports_no_day_and_no_fabricated_values(self) -> None:
        snapshot = self.data.snapshot(date(2026, 12, 16))
        self.assertIsNone(snapshot.today)
        self.assertEqual(snapshot.recent_days, [])
        self.assertEqual(snapshot.detail_observation_count, 0)

    def test_stored_summary_is_read_with_its_ai_status_and_recommendations(self) -> None:
        generated_at = datetime(2026, 12, 16, 23, 0, tzinfo=timezone.utc)
        summary = build_daily_summary(date(2026, 12, 16), [], generated_at)
        payload = dict(
            summary.payload,
            ai_summary_status="generated",
            ai_summary_model="qwen3:8b",
            achievements=["Finished the tests"],
        )
        self.store.commit_daily_summary(
            type(summary)(
                summary_date=summary.summary_date,
                generated_at=summary.generated_at,
                total_active_usage_seconds=summary.total_active_usage_seconds,
                total_idle_seconds=summary.total_idle_seconds,
                category_durations_seconds=summary.category_durations_seconds,
                observation_count=summary.observation_count,
                payload=payload,
            )
        )

        snapshot = self.data.snapshot(date(2026, 12, 16))

        assert snapshot.today is not None
        self.assertEqual(snapshot.today.ai_status, "generated")
        self.assertEqual(snapshot.today.model_name, "qwen3:8b")
        self.assertEqual(snapshot.today.recommendations["achievements"], ["Finished the tests"])
        self.assertEqual(snapshot.today.recommendations["potential_distractions"], [])
        self.assertEqual(len(snapshot.recent_days), 1)

    def test_summary_without_ai_fields_reports_not_recorded_status(self) -> None:
        generated_at = datetime(2026, 12, 15, 23, 0, tzinfo=timezone.utc)
        summary = build_daily_summary(date(2026, 12, 15), [], generated_at)
        self.store.commit_daily_summary(summary)

        snapshot = self.data.snapshot(date(2026, 12, 15))

        assert snapshot.today is not None
        self.assertEqual(snapshot.today.ai_status, "not_recorded")
        self.assertIsNone(snapshot.today.model_name)


if __name__ == "__main__":
    unittest.main()
