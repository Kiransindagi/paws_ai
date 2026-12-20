import sqlite3
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from paws_ai.intelligence.summaries.builder import build_daily_summary
from paws_ai.monitoring.models import ActivityObservation
from paws_ai.storage.database import ActivityStore
from paws_ai.storage.retention import RetentionManager, SummaryGenerationError


def _observation(observed_at: datetime, is_idle: bool = False) -> ActivityObservation:
    return ActivityObservation(
        observed_at=observed_at,
        application="editor.exe",
        process_name="editor.exe",
        window_title="A local project",
        ocr_text="temporary OCR text",
        activity_category="unclassified",
        confidence=0.0,
        ocr_confidence=0.8,
        duration_seconds=20.0,
        is_idle=is_idle,
        screen_changed=True,
    )


class ActivityStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_directory.cleanup)
        self.store = ActivityStore(Path(self.temp_directory.name) / "activity.sqlite3")
        self.store.initialize()

    def test_round_trips_observations_without_screenshot_columns(self) -> None:
        now = datetime.now().astimezone()
        observation_id = self.store.add_observation(_observation(now))

        rows = self.store.observations_for_date(now.date())

        self.assertGreater(observation_id, 0)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].ocr_text, "temporary OCR text")
        self.assertEqual(rows[0].ocr_confidence, 0.8)
        self.assertEqual(rows[0].application, "editor.exe")
        self.assertNotIn("screenshot", self.store.table_columns("activity_observations"))
        self.assertNotIn("image_blob", self.store.table_columns("activity_observations"))

    def test_classification_updates_existing_observation_without_new_memory(self) -> None:
        now = datetime.now().astimezone()
        observation_id = self.store.add_observation(_observation(now))

        updated = self.store.update_classification(
            observation_id,
            "coding",
            0.88,
        )

        self.assertTrue(updated)
        observation = self.store.observations_for_date(now.date())[0]
        self.assertEqual(observation.activity_category, "coding")
        self.assertEqual(observation.confidence, 0.88)
        self.assertEqual(self.store.observation_count(), 1)
        self.assertFalse(self.store.update_classification(999, "coding", 0.8))

    def test_schema_initialization_is_idempotent(self) -> None:
        self.store.initialize()
        self.store.initialize()

        self.assertEqual(self.store.observation_count(), 0)

    def test_schema_upgrade_adds_ocr_confidence_column(self) -> None:
        legacy_store = ActivityStore(Path(self.temp_directory.name) / "legacy.sqlite3")
        old_columns = """
            CREATE TABLE activity_observations (
                id INTEGER PRIMARY KEY,
                observed_at_utc TEXT NOT NULL,
                local_date TEXT NOT NULL,
                application TEXT NOT NULL,
                process_name TEXT NOT NULL,
                window_title TEXT NOT NULL,
                ocr_text TEXT,
                activity_category TEXT NOT NULL,
                confidence REAL NOT NULL,
                duration_seconds REAL NOT NULL,
                is_idle INTEGER NOT NULL,
                screen_changed INTEGER NOT NULL,
                ocr_suppressed_sensitive INTEGER NOT NULL
            );
            PRAGMA user_version = 1;
        """
        connection = sqlite3.connect(legacy_store.path)
        try:
            connection.executescript(old_columns)
        finally:
            connection.close()

        legacy_store.initialize()

        self.assertIn(
            "ocr_confidence",
            legacy_store.table_columns("activity_observations"),
        )

    def test_summary_is_committed_before_expired_observations_are_deleted(self) -> None:
        now = datetime(2026, 12, 9, 20, tzinfo=UTC)
        old_observation = _observation(now - timedelta(hours=25))
        local_summary_date = old_observation.observed_at.astimezone().date()
        self.store.add_observation(old_observation)
        manager = RetentionManager(self.store)

        manager.recover_unfinished_jobs(now)
        report = manager.run(now)

        summary = self.store.get_summary(local_summary_date)
        self.assertIsNotNone(summary)
        assert summary is not None
        self.assertEqual(summary["summary_method"], "local_aggregate_v1")
        self.assertEqual(self.store.observation_count(), 0)
        self.assertEqual(report.observations_deleted, 1)
        self.assertEqual(report.summaries_created, 1)
        self.assertNotIn("temporary OCR text", str(summary))

    def test_failed_summary_does_not_schedule_immediate_maintenance(self) -> None:
        now = datetime(2026, 12, 9, 20, tzinfo=UTC)
        self.store.add_observation(_observation(now - timedelta(hours=25)))

        def failing_summary(summary_date, observations, generated_at):
            raise RuntimeError("summary unavailable")

        manager = RetentionManager(self.store, failing_summary)
        manager.recover_unfinished_jobs(now)
        with self.assertRaises(SummaryGenerationError):
            manager.run(now)

        # The unsummarized observation must be kept, and the next wake-up must
        # not be an immediate (0.1 s) spin caused by its past expiry.
        self.assertEqual(self.store.observation_count(), 1)
        self.assertGreater(manager.seconds_until_next_run(now), 60.0)

    def test_details_expire_at_the_exact_rolling_twenty_four_hour_boundary(self) -> None:
        observed_at = datetime(2026, 12, 8, 12, tzinfo=UTC)
        observation = _observation(observed_at)
        self.store.add_observation(observation)
        manager = RetentionManager(self.store)

        before_expiration = observed_at + timedelta(hours=24) - timedelta(seconds=1)
        manager.recover_unfinished_jobs(before_expiration)
        manager.run(before_expiration)
        self.assertEqual(self.store.observation_count(), 1)

        expiration = observed_at + timedelta(hours=24)
        manager.run(expiration)
        self.assertEqual(self.store.observation_count(), 0)

    def test_summary_failure_never_deletes_unsummarized_observations(self) -> None:
        now = datetime(2026, 12, 9, 20, tzinfo=UTC)
        old_observation = _observation(now - timedelta(hours=25))
        self.store.add_observation(old_observation)

        def fail_summary(
            _summary_date: date,
            _observations: list[ActivityObservation],
            _generated_at: datetime,
        ):
            raise RuntimeError("local summary unavailable")

        manager = RetentionManager(self.store, fail_summary)
        manager.recover_unfinished_jobs(now)

        with (
            self.assertLogs(
                "paws_ai.storage.retention",
                level="WARNING",
            ) as captured,
            self.assertRaises(SummaryGenerationError),
        ):
            manager.run(now)

        log_output = "\n".join(captured.output)
        self.assertIn("stage=daily_summary_generation", log_output)
        self.assertIn("error_category=RuntimeError", log_output)
        self.assertIn("observation_count=1", log_output)
        self.assertNotIn("local summary unavailable", log_output)
        self.assertEqual(self.store.observation_count(), 1)
        self.assertFalse(
            self.store.has_daily_summary(old_observation.observed_at.astimezone().date())
        )

    def test_summary_expires_at_exactly_forty_days_after_generation(self) -> None:
        generated_at = datetime(2026, 10, 1, 12, tzinfo=UTC)
        summary = build_daily_summary(date(2026, 10, 1), [], generated_at)
        self.store.commit_daily_summary(summary)
        manager = RetentionManager(self.store)

        before_expiration = generated_at + timedelta(days=40) - timedelta(seconds=1)
        expiration = generated_at + timedelta(days=40)

        manager.run(before_expiration)
        self.assertIsNotNone(self.store.get_summary(date(2026, 10, 1)))

        manager.run(expiration)
        self.assertIsNone(self.store.get_summary(date(2026, 10, 1)))

    def test_retention_periods_can_be_configured(self) -> None:
        local_tz = datetime.now().astimezone().tzinfo
        now = datetime(2026, 12, 10, 6, 0, tzinfo=local_tz)
        old_observation = _observation(now - timedelta(hours=13))
        summary_date = old_observation.observed_at.astimezone().date()
        self.store.add_observation(old_observation)
        manager = RetentionManager(
            self.store,
            detail_retention=timedelta(hours=12),
            summary_retention=timedelta(days=2),
        )

        manager.recover_unfinished_jobs(now)
        manager.run(now)

        summary = self.store.get_summary(summary_date)
        self.assertIsNotNone(summary)
        self.assertEqual(self.store.observation_count(), 0)
        before_expiration = now + timedelta(days=2) - timedelta(seconds=1)
        manager.run(before_expiration)
        self.assertIsNotNone(self.store.get_summary(summary_date))
        manager.run(now + timedelta(days=2))
        self.assertIsNone(self.store.get_summary(summary_date))

    def test_restart_recovery_requeues_running_summary_jobs(self) -> None:
        now = datetime(2026, 12, 9, 20, tzinfo=UTC)
        old_observation = _observation(now - timedelta(hours=25))
        summary_date = old_observation.observed_at.astimezone().date()
        self.store.add_observation(old_observation)
        self.store.recover_unfinished_jobs(now.astimezone().date(), now)
        self.store.mark_summary_running(summary_date, now)

        manager = RetentionManager(self.store)
        manager.recover_unfinished_jobs(now)
        manager.run(now)

        self.assertTrue(self.store.has_daily_summary(summary_date))
        self.assertEqual(self.store.observation_count(), 0)

    def test_retention_run_stops_cleanly_when_stop_requested(self) -> None:
        now = datetime(2026, 12, 12, 20, tzinfo=UTC)
        self.store.add_observation(_observation(now - timedelta(days=2)))
        self.store.add_observation(_observation(now - timedelta(days=1)))
        calls: list[date] = []

        def slow_gen(summary_date: date, observations: object, generated_at: datetime):
            calls.append(summary_date)
            raise AssertionError("Should not run once stop_requested is True")

        manager = RetentionManager(self.store, summary_generator=slow_gen)
        manager.recover_unfinished_jobs(now)
        report = manager.run(now, stop_requested=lambda: True)
        self.assertEqual(calls, [])
        self.assertEqual(report.summaries_created, 0)
        self.assertEqual(report.observations_deleted, 0)

    def test_monitoring_shutdown_cancels_active_summary_without_stall(self) -> None:
        import threading
        import time

        from paws_ai.core.config import Settings
        from paws_ai.monitoring.service import ActivityMonitoringController

        now = datetime.now().astimezone()
        self.store.add_observation(_observation(now - timedelta(days=1)))
        entered = threading.Event()
        cancelled = threading.Event()

        def cancellable_summary(
            summary_date: date,
            observations: object,
            generated_at: datetime,
        ):
            entered.set()
            if not cancelled.wait(timeout=4.0):
                raise TimeoutError("cancel callback was never invoked")
            raise RuntimeError("cancelled")

        cfg = Settings(activity_database_path=self.store.path)
        ctrl = ActivityMonitoringController(
            cfg,
            summary_generator=cancellable_summary,
            cancel_active_work=cancelled.set,
        )
        ctrl.start_background()
        self.assertTrue(entered.wait(timeout=3.0))
        started = time.monotonic()
        with self.assertLogs("paws_ai.monitoring.service", level="INFO") as logs:
            ctrl.shutdown(timeout_seconds=2.0)
        elapsed = time.monotonic() - started
        self.assertTrue(cancelled.is_set())
        self.assertLess(elapsed, 2.0)
        self.assertFalse(any("worker_still_running" in m for m in logs.output))


if __name__ == "__main__":
    unittest.main()
