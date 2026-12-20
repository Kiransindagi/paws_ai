"""Integration tests for non-blocking background dashboard database operations."""

from __future__ import annotations

import os
import tempfile
import threading
import time
import unittest
from datetime import UTC, date, datetime
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from paws_ai.dashboard.data import DashboardData
from paws_ai.dashboard.window import DashboardWindow
from paws_ai.dashboard.workers import DashboardWorkerManager, SnapshotResult
from paws_ai.intelligence.summaries.builder import build_daily_summary
from paws_ai.storage.database import ActivityStore
from paws_ai.monitoring.models import ActivityObservation

TODAY = date(2026, 12, 20)


class _Signal:
    def __init__(self) -> None:
        self._slots: list = []

    def connect(self, slot) -> None:
        self._slots.append(slot)

    def emit(self, *args) -> None:
        for slot in list(self._slots):
            slot(*args)


class _FakeMonitoring:
    def __init__(self) -> None:
        self.monitoring_changed = _Signal()
        self.status_changed = _Signal()
        self.is_enabled = False
        self.calls: list[bool] = []

    def set_enabled(self, enabled: bool) -> None:
        self.is_enabled = enabled
        self.calls.append(enabled)
        self.monitoring_changed.emit(enabled)


class DashboardAsyncWorkerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "activity.sqlite3"
        self.store = ActivityStore(self.db_path)
        self.store.initialize()
        obs = ActivityObservation(
            observed_at=datetime(2026, 12, 20, 9, 30, tzinfo=UTC),
            application="Code.exe",
            process_name="Code.exe",
            window_title="app.py",
            ocr_text=None,
            activity_category="coding",
            confidence=0.9,
            duration_seconds=600.0,
        )
        self.store.add_observation(obs)
        summary = build_daily_summary(
            TODAY,
            [obs],
            datetime(2026, 12, 20, 23, 0, tzinfo=UTC),
        )
        self.store.commit_daily_summary(summary)
        self.data = DashboardData(self.store)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _pump_until(self, predicate, timeout: float = 5.0) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.app.processEvents()
            if predicate():
                return True
            time.sleep(0.01)
        return predicate()

    def test_snapshot_timeline_and_analytics_run_on_background_thread(self) -> None:
        main_thread_id = threading.get_ident()
        timeline_threads: list[int] = []
        analytics_threads: list[int] = []
        orig_timeline = self.data.timeline
        orig_analytics = self.data.analytics_engine.get_analytics_for_date

        def wrapped_timeline(day: date):
            timeline_threads.append(threading.get_ident())
            return orig_timeline(day)

        def wrapped_analytics(day: date):
            analytics_threads.append(threading.get_ident())
            return orig_analytics(day)

        manager = DashboardWorkerManager(self.data, throttle_ms=0)
        done = threading.Event()
        manager.on_snapshot_ready = lambda _snap, _day: done.set()
        try:
            with (
                patch.object(self.data, "timeline", side_effect=wrapped_timeline),
                patch.object(
                    self.data.analytics_engine,
                    "get_analytics_for_date",
                    side_effect=wrapped_analytics,
                ),
            ):
                manager.refresh_snapshot(TODAY)
                self.assertTrue(self._pump_until(done.is_set))
        finally:
            manager.shutdown()

        self.assertTrue(timeline_threads)
        self.assertTrue(analytics_threads)
        self.assertTrue(all(tid != main_thread_id for tid in timeline_threads))
        self.assertTrue(all(tid != main_thread_id for tid in analytics_threads))
        self.assertGreaterEqual(manager.last_refresh_duration_ms, 0.0)
        self.assertEqual(len(manager.latest_timeline), 1)
        self.assertIsNotNone(manager.latest_analytics)

    def test_monitoring_changed_performs_no_gui_thread_db_reads(self) -> None:
        monitoring = _FakeMonitoring()
        window = DashboardWindow(
            self.data,
            today_provider=lambda: TODAY,
            monitoring=monitoring,
            confirm=lambda _t, _m: True,
        )
        main_thread_id = threading.get_ident()
        gui_db_calls: list[str] = []
        orig_timeline = self.data.timeline
        orig_analytics = self.data.get_analytics_for_date

        def spy_timeline(day: date):
            if threading.get_ident() == main_thread_id:
                gui_db_calls.append("timeline")
            return orig_timeline(day)

        def spy_analytics(day: date):
            if threading.get_ident() == main_thread_id:
                gui_db_calls.append("analytics")
            return orig_analytics(day)

        try:
            with (
                patch.object(self.data, "timeline", side_effect=spy_timeline),
                patch.object(self.data, "get_analytics_for_date", side_effect=spy_analytics),
            ):
                monitoring.is_enabled = True
                monitoring.monitoring_changed.emit(True)
                self.assertTrue(
                    self._pump_until(lambda: not window._worker_manager.is_refreshing)
                )
        finally:
            window.close()

        self.assertEqual(gui_db_calls, [])
        self.assertEqual(window._act_timeline.rowCount(), 1)
        self.assertIn("Active", window._sb_monitoring_pill._label.text())

    def test_overlapping_and_throttled_refreshes_coalesce(self) -> None:
        manager = DashboardWorkerManager(self.data, throttle_ms=150)
        completed: list[date] = []
        manager.on_snapshot_ready = lambda _snap, day: completed.append(day)
        try:
            manager.refresh_snapshot(TODAY)
            manager.refresh_snapshot(TODAY)
            manager.refresh_snapshot(TODAY)
            self.assertTrue(self._pump_until(lambda: len(completed) >= 1))
            time.sleep(0.25)
            self._pump_until(lambda: len(completed) >= 2, timeout=2.0)
        finally:
            manager.shutdown()

        # Burst of 3 collapses to at most 2 runs (initial + 1 coalesced trailing refresh).
        self.assertGreaterEqual(len(completed), 1)
        self.assertLessEqual(len(completed), 2)

    def test_stale_snapshot_results_are_ignored(self) -> None:
        manager = DashboardWorkerManager(self.data, throttle_ms=0)
        received: list[int] = []
        manager.on_snapshot_ready = lambda snap, _day: received.append(
            snap.detail_observation_count
        )
        try:
            # Pretend request #5 is already the latest.
            manager._latest_snapshot_request_id = 5
            stale = self.data.snapshot(TODAY)
            manager._on_snapshot_ready(
                SnapshotResult(snapshot=stale, today=TODAY, request_id=3)
            )
            self.assertEqual(received, [])

            manager._on_snapshot_ready(
                SnapshotResult(snapshot=stale, today=TODAY, request_id=5)
            )
            self.assertEqual(received, [stale.detail_observation_count])
        finally:
            manager.shutdown()

    def test_navigation_preserved_during_async_refresh_and_shutdown(self) -> None:
        window = DashboardWindow(
            self.data,
            today_provider=lambda: TODAY,
            confirm=lambda _t, _m: True,
        )
        try:
            window._sidebar.setCurrentRow(1)  # Activity page
            window.refresh()
            self.assertEqual(window._sidebar.currentRow(), 1)
            self.assertTrue(
                self._pump_until(lambda: not window._worker_manager.is_refreshing)
            )
            self.assertEqual(window._sidebar.currentRow(), 1)
        finally:
            window.close()


if __name__ == "__main__":
    unittest.main()
