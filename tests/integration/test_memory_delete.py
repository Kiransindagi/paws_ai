import sqlite3
import tempfile
import unittest
from datetime import UTC, date, datetime
from pathlib import Path

from paws_ai.dashboard.data import DashboardData
from paws_ai.intelligence.summaries.builder import build_daily_summary
from paws_ai.monitoring.models import ActivityObservation
from paws_ai.storage.database import ActivityStore

DAY_A = date(2026, 12, 14)
DAY_B = date(2026, 12, 15)


def _observation(day: date, hour: int) -> ActivityObservation:
    local_tz = datetime.now().astimezone().tzinfo
    return ActivityObservation(
        observed_at=datetime(day.year, day.month, day.day, hour, 0, tzinfo=local_tz),
        application="editor.exe",
        process_name="editor.exe",
        window_title="title",
        ocr_text=None,
        activity_category="coding",
        confidence=0.9,
        duration_seconds=60.0,
    )


class DeleteOneDayTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "activity.sqlite3"
        self.store = ActivityStore(self.path)
        self.store.initialize()
        self.data = DashboardData(self.store)
        for day in (DAY_A, DAY_B):
            self.store.add_observation(_observation(day, 9))
            self.store.add_observation(_observation(day, 10))
            summary = build_daily_summary(day, [], datetime(2026, 12, 16, tzinfo=UTC))
            self.store.commit_daily_summary(summary)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _count(self, sql: str, params: tuple = ()) -> int:
        connection = sqlite3.connect(self.path)
        try:
            return connection.execute(sql, params).fetchone()[0]
        finally:
            connection.close()

    def test_deleting_one_day_removes_only_that_day(self) -> None:
        counts = self.data.delete_day(DAY_A)

        self.assertEqual(counts["observations"], 2)
        self.assertEqual(counts["summaries"], 1)
        self.assertIsNone(self.store.get_summary(DAY_A))
        self.assertIsNotNone(self.store.get_summary(DAY_B), "other day was deleted")
        self.assertEqual(
            self._count(
                "SELECT COUNT(*) FROM activity_observations WHERE local_date = ?",
                (DAY_B.isoformat(),),
            ),
            2,
        )

    def test_deleting_a_day_with_no_data_is_a_safe_no_op(self) -> None:
        counts = self.data.delete_day(date(2000, 1, 1))
        self.assertEqual(counts, {"observations": 0, "summaries": 0, "jobs": 0})
        self.assertIsNotNone(self.store.get_summary(DAY_A))
        self.assertIsNotNone(self.store.get_summary(DAY_B))


if __name__ == "__main__":
    unittest.main()
