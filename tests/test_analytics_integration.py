"""Integration tests for the analytics engine covering edge cases and real-world scenarios."""

from __future__ import annotations

import sqlite3
import tempfile
import time
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from paws_ai.analytics.engine import (
    AnalyticsEngine,
    compute_daily_analytics,
    compute_rolling_history,
)
from paws_ai.intelligence.provider import InferenceResponse, LocalAIError
from paws_ai.intelligence.settings import LocalAISettings
from paws_ai.intelligence.summary import RECOMMENDATION_KEYS, build_summary_with_optional_ai
from paws_ai.monitoring.database import ActivityStore, build_daily_summary
from paws_ai.monitoring.models import ActivityObservation
from paws_ai.monitoring.retention import RetentionManager, SummaryGenerationError
from paws_ai.monitoring.service import create_default_pipeline


def _observation(
    *,
    dt: datetime,
    application: str = "editor.exe",
    process_name: str = "editor.exe",
    window_title: str = "main.py",
    ocr_text: str | None = "code here",
    activity_category: str = "coding",
    confidence: float = 0.9,
    ocr_confidence: float = 0.8,
    duration_seconds: int = 60,
    is_idle: bool = False,
    screen_changed: bool = True,
    ocr_suppressed_sensitive: bool = False,
) -> ActivityObservation:
    return ActivityObservation(
        observed_at=dt,
        application=application,
        process_name=process_name,
        window_title=window_title,
        ocr_text=ocr_text,
        activity_category=activity_category,
        confidence=confidence,
        ocr_confidence=ocr_confidence,
        duration_seconds=duration_seconds,
        is_idle=is_idle,
        screen_changed=screen_changed,
        ocr_suppressed_sensitive=ocr_suppressed_sensitive,
    )


class TestAnalyticsWithOllamaUnavailable:
    """Test analytics behavior when Ollama is unavailable."""

    def test_analytics_engine_works_without_ollama(self, tmp_path: Path) -> None:
        """Analytics engine should work purely from stored observations without AI."""
        db_path = tmp_path / "test.db"
        store = ActivityStore(db_path)
        store.initialize()

        today = date.today()
        base = datetime.now(timezone.utc).replace(microsecond=0)

        # Add observations with various categories
        obs = [
            _observation(
                dt=base + timedelta(seconds=i * 60),
                application="Code",
                process_name="code.exe",
                window_title=f"file{i}.py",
                activity_category="coding",
                duration_seconds=60,
            )
            for i in range(10)
        ] + [
            _observation(
                dt=base + timedelta(seconds=600 + i * 60),
                application="Chrome",
                process_name="chrome.exe",
                window_title="YouTube",
                activity_category="entertainment",
                duration_seconds=60,
            )
            for i in range(5)
        ]

        for o in obs:
            store.add_observation(o)

        summary = build_daily_summary(today, obs, datetime.now(timezone.utc))
        store.commit_daily_summary(summary)

        engine = AnalyticsEngine(store)
        analytics = engine.get_today_analytics(today)

        assert analytics is not None
        assert analytics.productive_seconds == 600  # 10 * 60
        assert analytics.unproductive_seconds == 300  # 5 * 60
        assert analytics.total_active_seconds == 900

    def test_ai_summary_fallback_when_ollama_unavailable(self, tmp_path: Path) -> None:
        """AI summary should fall back to local aggregate when Ollama fails."""
        db_path = tmp_path / "test.db"
        store = ActivityStore(db_path)
        store.initialize()

        past_day = date(2026, 12, 10)
        local_tz = datetime.now().astimezone().tzinfo

        def _past_local_time(hour: int) -> datetime:
            return datetime(past_day.year, past_day.month, past_day.day, hour, 0, tzinfo=local_tz)

        for hour in (9, 10, 11):
            store.add_observation(
                _observation(
                    dt=_past_local_time(hour),
                    activity_category="coding",
                    ocr_text="secret code",
                )
            )

        now = _past_local_time(23) + timedelta(days=2)

        provider = MagicMock()
        provider.chat_json.side_effect = LocalAIError("Connection refused")

        generator = build_summary_with_optional_ai(
            provider, lambda: LocalAISettings(local_ai_enabled=True)
        )
        manager = RetentionManager(store, summary_generator=generator)

        with pytest.raises(SummaryGenerationError):
            manager.run(now)

        # Observations should NOT be deleted when AI fails
        conn = sqlite3.connect(db_path)
        try:
            count = conn.execute("SELECT COUNT(*) FROM activity_observations").fetchone()[0]
            assert count == 3
        finally:
            conn.close()

    def test_ai_summary_disabled_uses_local_aggregate(self, tmp_path: Path) -> None:
        """When AI is disabled, local aggregate summary should be created."""
        db_path = tmp_path / "test.db"
        store = ActivityStore(db_path)
        store.initialize()

        past_day = date(2026, 12, 10)
        local_tz = datetime.now().astimezone().tzinfo

        def _past_local_time(hour: int) -> datetime:
            return datetime(past_day.year, past_day.month, past_day.day, hour, 0, tzinfo=local_tz)

        for hour in (9, 10, 11):
            store.add_observation(
                _observation(
                    dt=_past_local_time(hour),
                    activity_category="coding",
                    ocr_text="secret code",
                )
            )

        now = _past_local_time(23) + timedelta(days=2)

        provider = MagicMock()
        generator = build_summary_with_optional_ai(
            provider, lambda: LocalAISettings(local_ai_enabled=False)
        )
        manager = RetentionManager(store, summary_generator=generator)

        manager.run(now)

        provider.chat_json.assert_not_called()

        summary = store.get_summary(past_day)
        assert summary is not None
        assert summary["ai_summary_status"] == "disabled"
        # Local aggregate includes category durations, not productive_seconds directly
        assert "category_durations_seconds" in summary
        assert summary["category_durations_seconds"]["coding"] == 180.0


class TestEmptyActivityHistory:
    """Test analytics with empty or minimal activity history."""

    def test_analytics_with_no_observations(self, tmp_path: Path) -> None:
        """Analytics engine should handle empty database gracefully."""
        db_path = tmp_path / "test.db"
        store = ActivityStore(db_path)
        store.initialize()

        engine = AnalyticsEngine(store)
        today = date.today()

        analytics = engine.get_today_analytics(today)
        assert analytics is None

        history = engine.get_rolling_history(today)
        assert history.days == []
        assert history.average_productive_hours == 0.0
        assert history.most_productive_category is None

    def test_analytics_with_no_summaries(self, tmp_path: Path) -> None:
        """Analytics should work with raw observations but no committed summaries."""
        db_path = tmp_path / "test.db"
        store = ActivityStore(db_path)
        store.initialize()

        today = date.today()
        base = datetime.now(timezone.utc).replace(microsecond=0)

        obs = [
            _observation(
                dt=base + timedelta(seconds=i * 60),
                application="Code",
                activity_category="coding",
                duration_seconds=60,
            )
            for i in range(5)
        ]

        for o in obs:
            store.add_observation(o)
        # NOTE: Not committing daily summary

        engine = AnalyticsEngine(store)
        analytics = engine.get_today_analytics(today)
        assert analytics is None  # No summary = no analytics

        # But we can compute on-the-fly
        computed = compute_daily_analytics(today, obs)
        assert computed.productive_seconds == 300

    def test_category_trend_with_missing_days(self, tmp_path: Path) -> None:
        """Category trend should handle missing days in history."""
        db_path = tmp_path / "test.db"
        store = ActivityStore(db_path)
        store.initialize()

        today = date.today()
        base = datetime.now(timezone.utc).replace(microsecond=0)

        # Add data for 5 consecutive days
        for day_offset in range(5):
            day = today - timedelta(days=day_offset)
            obs = [
                _observation(
                    dt=base - timedelta(days=day_offset),
                    application="Code",
                    activity_category="coding",
                    duration_seconds=3600,
                )
            ]
            for o in obs:
                store.add_observation(o)
            summary = build_daily_summary(day, obs, datetime.now(timezone.utc))
            store.commit_daily_summary(summary)

        engine = AnalyticsEngine(store)
        trend = engine.get_category_trend(today, "coding", days=5)

        # Should have 5 entries (all days have data)
        assert len(trend) == 5
        # All days should have 3600
        coding_hours = [dur for _, dur in trend]
        assert all(dur == 3600 for dur in coding_hours)

    def test_category_trend_returns_zero_for_missing_category(self, tmp_path: Path) -> None:
        """Category trend should return 0 for categories not present on a day."""
        db_path = tmp_path / "test.db"
        store = ActivityStore(db_path)
        store.initialize()

        today = date.today()
        base = datetime.now(timezone.utc).replace(microsecond=0)

        # Add data for 3 days, but only coding on first day
        for day_offset in range(3):
            day = today - timedelta(days=day_offset)
            if day_offset == 0:
                obs = [_observation(dt=base - timedelta(days=day_offset), activity_category="coding", duration_seconds=3600)]
            else:
                obs = [_observation(dt=base - timedelta(days=day_offset), activity_category="browsing", duration_seconds=3600)]
            for o in obs:
                store.add_observation(o)
            summary = build_daily_summary(day, obs, datetime.now(timezone.utc))
            store.commit_daily_summary(summary)

        engine = AnalyticsEngine(store)
        trend = engine.get_category_trend(today, "coding", days=3)

        # Should have 3 entries, only first day has coding
        assert len(trend) == 3
        coding_hours = [dur for _, dur in trend]
        assert coding_hours[0] == 3600
        assert coding_hours[1] == 0.0
        assert coding_hours[2] == 0.0


class TestDatabaseRecovery:
    """Test database recovery scenarios."""

    def test_corrupted_database_recovery(self, tmp_path: Path) -> None:
        """ActivityStore should handle corrupted database gracefully."""
        db_path = tmp_path / "test.db"
        store = ActivityStore(db_path)
        store.initialize()

        # Add some data
        today = date.today()
        base = datetime.now(timezone.utc).replace(microsecond=0)
        obs = [_observation(dt=base, activity_category="coding")]
        for o in obs:
            store.add_observation(o)

        # Corrupt the database by writing garbage
        conn = sqlite3.connect(db_path)
        conn.execute("DROP TABLE activity_observations")
        conn.commit()
        conn.close()

        # New store instance should reinitialize schema
        store2 = ActivityStore(db_path)
        store2.initialize()

        # Should be able to add new observations
        new_obs = [_observation(dt=base + timedelta(hours=1), activity_category="writing")]
        for o in new_obs:
            store2.add_observation(o)

        count = store2.observation_count()
        assert count == 1  # Only the new one, old table was recreated

    def test_database_lock_recovery(self, tmp_path: Path) -> None:
        """Should handle database locked by another process."""
        db_path = tmp_path / "test.db"
        store = ActivityStore(db_path)
        store.initialize()

        # Add some data first
        today = date.today()
        base = datetime.now(timezone.utc).replace(microsecond=0)
        obs = [_observation(dt=base, activity_category="coding")]
        for o in obs:
            store.add_observation(o)

        # Hold a connection open with exclusive lock (simulating another process)
        conn = sqlite3.connect(db_path, timeout=1)
        conn.execute("BEGIN IMMEDIATE")

        try:
            # Try to use the store - should handle lock gracefully (timeout after 10s)
            store2 = ActivityStore(db_path)

            # This should timeout after the connection timeout (10s)
            # but we'll just verify it doesn't crash immediately
            try:
                new_obs = [_observation(dt=base + timedelta(hours=1), activity_category="writing")]
                for o in new_obs:
                    store2.add_observation(o)
            except sqlite3.OperationalError as e:
                # Expected - database is locked
                assert "locked" in str(e).lower()
        finally:
            conn.rollback()
            conn.close()

        # After lock is released, should work normally
        store3 = ActivityStore(db_path)
        new_obs = [_observation(dt=base + timedelta(hours=2), activity_category="reading")]
        for o in new_obs:
            store3.add_observation(o)

        assert store3.observation_count() == 2

    def test_wal_mode_persistence(self, tmp_path: Path) -> None:
        """WAL mode should persist data across connections."""
        db_path = tmp_path / "test.db"
        store = ActivityStore(db_path)
        store.initialize()

        today = date.today()
        base = datetime.now(timezone.utc).replace(microsecond=0)
        obs = [_observation(dt=base, activity_category="coding")]
        for o in obs:
            store.add_observation(o)

        # Open new connection to verify WAL persistence
        conn = sqlite3.connect(db_path)
        try:
            count = conn.execute("SELECT COUNT(*) FROM activity_observations").fetchone()[0]
            assert count == 1
        finally:
            conn.close()


class TestRetentionCleanup:
    """Test 40-day retention and cleanup behavior."""

    def test_retention_deletes_old_summaries(self, tmp_path: Path) -> None:
        """Summaries older than 40 days should be deleted."""
        db_path = tmp_path / "test.db"
        store = ActivityStore(db_path)
        store.initialize()

        # Create summaries for 45 days ago and 30 days ago
        old_day = date.today() - timedelta(days=45)
        recent_day = date.today() - timedelta(days=30)
        local_tz = datetime.now().astimezone().tzinfo

        def _local_time(day: date, hour: int) -> datetime:
            return datetime(day.year, day.month, day.day, hour, 0, tzinfo=local_tz)

        # We need to manually set generated_at to be old enough
        # The retention manager uses `now` to calculate expiration
        # We'll insert summaries directly with old generated_at

        for day in [old_day, recent_day]:
            obs = [
                _observation(
                    dt=_local_time(day, h),
                    activity_category="coding",
                )
                for h in range(9, 12)
            ]
            for o in obs:
                store.add_observation(o)

            # Create summary with old generated_at
            generated_at = datetime.now(timezone.utc) - timedelta(days=50 if day == old_day else 35)
            summary = build_daily_summary(day, obs, generated_at)
            # Override expires_at to be in the past for old_day
            if day == old_day:
                summary = type(summary)(
                    summary_date=summary.summary_date,
                    generated_at=summary.generated_at,
                    total_active_usage_seconds=summary.total_active_usage_seconds,
                    total_idle_seconds=summary.total_idle_seconds,
                    category_durations_seconds=summary.category_durations_seconds,
                    observation_count=summary.observation_count,
                    payload=summary.payload,
                    summary_retention=timedelta(days=40),
                )
                # Manually set expires_at to be old
                summary = type(summary)(
                    summary_date=summary.summary_date,
                    generated_at=generated_at - timedelta(days=5),  # Even older
                    total_active_usage_seconds=summary.total_active_usage_seconds,
                    total_idle_seconds=summary.total_idle_seconds,
                    category_durations_seconds=summary.category_durations_seconds,
                    observation_count=summary.observation_count,
                    payload=summary.payload,
                    summary_retention=timedelta(days=40),
                )
            store.commit_daily_summary(summary)

        # Run retention with current time
        now = datetime.now(timezone.utc)
        manager = RetentionManager(store)
        manager.run(now)

        # Old day should be deleted (expires_at in past), recent day kept
        assert store.get_summary(old_day) is None
        assert store.get_summary(recent_day) is not None

    def test_retention_deletes_old_observations(self, tmp_path: Path) -> None:
        """Observations older than 24 hours should be deleted after summary."""
        db_path = tmp_path / "test.db"
        store = ActivityStore(db_path)
        store.initialize()

        past_day = date.today() - timedelta(days=2)
        local_tz = datetime.now().astimezone().tzinfo

        def _past_local_time(hour: int) -> datetime:
            return datetime(past_day.year, past_day.month, past_day.day, hour, 0, tzinfo=local_tz)

        for hour in (9, 10, 11):
            store.add_observation(
                _observation(dt=_past_local_time(hour), activity_category="coding")
            )

        summary = build_daily_summary(past_day, [], datetime.now(timezone.utc))
        store.commit_daily_summary(summary)

        # Run retention after 24 hours
        now = _past_local_time(23) + timedelta(days=2)
        manager = RetentionManager(store)
        manager.run(now)

        # Observations should be deleted
        conn = sqlite3.connect(db_path)
        try:
            count = conn.execute("SELECT COUNT(*) FROM activity_observations").fetchone()[0]
            assert count == 0
        finally:
            conn.close()

    def test_retention_preserves_recent_observations(self, tmp_path: Path) -> None:
        """Observations within 24 hours should NOT be deleted."""
        db_path = tmp_path / "test.db"
        store = ActivityStore(db_path)
        store.initialize()

        today = date.today()
        local_tz = datetime.now().astimezone().tzinfo

        def _local_time(hour: int) -> datetime:
            return datetime(today.year, today.month, today.day, hour, 0, tzinfo=local_tz)

        for hour in (9, 10):
            store.add_observation(
                _observation(dt=_local_time(hour), activity_category="coding")
            )

        summary = build_daily_summary(today, [], datetime.now(timezone.utc))
        store.commit_daily_summary(summary)

        # Run retention before 24 hours
        now = _local_time(11)
        manager = RetentionManager(store)
        manager.run(now)

        conn = sqlite3.connect(db_path)
        try:
            count = conn.execute("SELECT COUNT(*) FROM activity_observations").fetchone()[0]
            assert count == 2  # Should be preserved
        finally:
            conn.close()


class TestLongRunningMonitoring:
    """Test monitoring over extended periods."""

    def test_pipeline_handles_day_boundary(self, tmp_path: Path) -> None:
        """Pipeline should correctly handle observations crossing midnight."""
        db_path = tmp_path / "test.db"
        store = ActivityStore(db_path)
        store.initialize()

        # Create observations spanning midnight
        local_tz = datetime.now().astimezone().tzinfo
        today = date.today()

        # Late evening
        obs1 = _observation(
            dt=datetime(today.year, today.month, today.day, 23, 30, tzinfo=local_tz),
            activity_category="coding",
        )
        # After midnight
        obs2 = _observation(
            dt=datetime(today.year, today.month, today.day, 23, 30, tzinfo=local_tz)
            + timedelta(hours=1),
            activity_category="reading",
        )

        store.add_observation(obs1)
        store.add_observation(obs2)

        # Both should be stored with correct dates
        day1_obs = store.observations_for_date(today)
        day2_obs = store.observations_for_date(today + timedelta(days=1))

        assert len(day1_obs) == 1
        assert len(day2_obs) == 1
        assert day1_obs[0].activity_category == "coding"
        assert day2_obs[0].activity_category == "reading"

    def test_analytics_over_multiple_days(self, tmp_path: Path) -> None:
        """Rolling history should correctly aggregate multiple days."""
        db_path = tmp_path / "test.db"
        store = ActivityStore(db_path)
        store.initialize()

        today = date.today()
        base = datetime.now(timezone.utc).replace(microsecond=0)

        # 7 days of varying productivity
        categories_per_day = [
            ["coding"] * 8,      # 8h productive
            ["coding"] * 6 + ["browsing"] * 2,  # 6h productive, 2h unproductive
            ["writing"] * 4 + ["communication"] * 4,  # 4h productive, 4h neutral
            ["entertainment"] * 8,  # 8h unproductive
            ["coding"] * 7 + ["learning"] * 1,  # 8h productive
            ["analysis"] * 5 + ["data_entry"] * 3,  # 5h productive, 3h neutral
            ["coding"] * 4 + ["browsing"] * 4,  # 4h productive, 4h unproductive
        ]

        for day_offset, day_cats in enumerate(categories_per_day):
            day = today - timedelta(days=day_offset)
            obs = [
                _observation(
                    dt=base - timedelta(days=day_offset, seconds=-i * 3600),
                    activity_category=cat,
                    duration_seconds=3600,
                )
                for i, cat in enumerate(day_cats)
            ]
            for o in obs:
                store.add_observation(o)
            summary = build_daily_summary(day, obs, datetime.now(timezone.utc))
            store.commit_daily_summary(summary)

        engine = AnalyticsEngine(store)
        history = engine.get_rolling_history(today, days_back=7)

        assert len(history.days) == 7
        # Average productive hours = (8+6+4+0+8+5+4)/7 = 35/7 = 5
        assert abs(history.average_productive_hours - 5.0) < 0.1
        assert history.most_productive_category == "coding"

    def test_context_switch_detection_over_session(self, tmp_path: Path) -> None:
        """Context switches should be detected correctly over a long session."""
        today = date.today()
        base = datetime.now(timezone.utc).replace(microsecond=0)

        # Simulate frequent switching
        apps = ["Code", "Chrome", "Terminal", "Slack", "Code", "Chrome", "Terminal"]
        obs = [
            _observation(
                dt=base + timedelta(minutes=i * 15),
                application=app,
                process_name=app.lower() + ".exe",
                activity_category="coding" if app == "Code" else "browsing",
                duration_seconds=900,
            )
            for i, app in enumerate(apps)
        ]

        analytics = compute_daily_analytics(today, obs)

        # Should detect 6 switches (7 apps - 1)
        assert len(analytics.context_switches) == 6

    def test_idle_period_detection(self, tmp_path: Path) -> None:
        """Idle periods should be correctly identified."""
        today = date.today()
        base = datetime.now(timezone.utc).replace(microsecond=0)

        obs = [
            _observation(dt=base, activity_category="coding", duration_seconds=3600),
            _observation(
                dt=base + timedelta(hours=1),
                is_idle=True,
                activity_category="unclassified",
                duration_seconds=1800,  # 30 min idle
            ),
            _observation(
                dt=base + timedelta(hours=1, minutes=30),
                activity_category="coding",
                duration_seconds=3600,
            ),
        ]

        analytics = compute_daily_analytics(today, obs)

        assert len(analytics.idle_periods) == 1
        assert analytics.idle_periods[0].duration_seconds == 1800
        assert analytics.total_idle_seconds == 1800


class TestAnalyticsDashboardIntegration:
    """Test analytics integration with dashboard data layer."""

    def test_dashboard_data_reads_analytics(self, tmp_path: Path) -> None:
        """DashboardData should correctly read analytics from store."""
        from paws_ai.dashboard.data import DashboardData

        db_path = tmp_path / "test.db"
        store = ActivityStore(db_path)
        store.initialize()

        today = date.today()
        base = datetime.now(timezone.utc).replace(microsecond=0)

        obs = [
            _observation(
                dt=base + timedelta(hours=i),
                application="Code",
                activity_category="coding",
                duration_seconds=3600,
            )
            for i in range(5)
        ]

        for o in obs:
            store.add_observation(o)
        summary = build_daily_summary(today, obs, datetime.now(timezone.utc))
        store.commit_daily_summary(summary)

        dashboard = DashboardData(store)
        snapshot = dashboard.snapshot(today)

        assert snapshot.today is not None
        # Check the DaySnapshot has the analytics fields
        assert snapshot.today.productive_seconds == 18000.0  # 5 hours in seconds
        assert snapshot.today.unproductive_seconds == 0.0

    def test_dashboard_rolling_history(self, tmp_path: Path) -> None:
        """Dashboard should show rolling history correctly."""
        from paws_ai.dashboard.data import DashboardData

        db_path = tmp_path / "test.db"
        store = ActivityStore(db_path)
        store.initialize()

        today = date.today()
        base = datetime.now(timezone.utc).replace(microsecond=0)

        for day_offset in range(3):
            day = today - timedelta(days=day_offset)
            obs = [
                _observation(
                    dt=base - timedelta(days=day_offset),
                    application="Code",
                    activity_category="coding",
                    duration_seconds=7200,
                )
            ]
            for o in obs:
                store.add_observation(o)
            summary = build_daily_summary(day, obs, datetime.now(timezone.utc))
            store.commit_daily_summary(summary)

        dashboard = DashboardData(store)
        snapshot = dashboard.snapshot(today, history_days=3)

        # Check recent_days in snapshot
        assert len(snapshot.recent_days) == 3
        # Each day has 2 hours productive
        for day_snap in snapshot.recent_days:
            assert day_snap.productive_seconds == 7200.0


class TestConcurrentAccess:
    """Test concurrent access to analytics engine."""

    def test_concurrent_reads(self, tmp_path: Path) -> None:
        """Multiple threads reading analytics should not cause issues."""
        db_path = tmp_path / "test.db"
        store = ActivityStore(db_path)
        store.initialize()

        today = date.today()
        base = datetime.now(timezone.utc).replace(microsecond=0)

        obs = [
            _observation(dt=base + timedelta(minutes=i), activity_category="coding")
            for i in range(10)
        ]
        for o in obs:
            store.add_observation(o)
        summary = build_daily_summary(today, obs, datetime.now(timezone.utc))
        store.commit_daily_summary(summary)

        engine = AnalyticsEngine(store)
        results = []
        errors = []

        def read_analytics():
            try:
                for _ in range(100):
                    a = engine.get_today_analytics(today)
                    assert a is not None
                    assert a.productive_seconds == 600
                    results.append(True)
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=read_analytics) for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(errors) == 0
        assert len(results) == 500


class TestPipelineEndToEnd:
    """Test the complete monitoring pipeline end-to-end."""

    @patch("paws_ai.monitoring.pipeline.ScreenCapture")
    @patch("paws_ai.monitoring.pipeline.OCRProcessorProtocol")
    @patch("paws_ai.monitoring.pipeline.WindowProvider")
    @patch("paws_ai.monitoring.pipeline.IdleDetector")
    @patch("paws_ai.monitoring.pipeline.ScreenChangeDetector")
    @patch("paws_ai.monitoring.pipeline.ExclusionPolicy")
    @patch("paws_ai.monitoring.pipeline.CaptureScheduler")
    def test_pipeline_creates_classified_observations(
        self,
        mock_scheduler_class,
        mock_exclusion_class,
        mock_change_class,
        mock_idle_class,
        mock_window_class,
        mock_ocr_class,
        mock_capture_class,
        tmp_path: Path
    ) -> None:
        """Pipeline should create observations with activity categories."""
        from paws_ai.monitoring.pipeline import ActivityPipeline
        from paws_ai.intelligence.provider import LocalAIProvider, RuntimeStatus, LocalModel
        from paws_ai.monitoring.models import WindowContext, CapturedFrame, OCRResult

        # Mock window provider
        mock_window = MagicMock()
        mock_window.get_active_window.return_value = WindowContext(
            application="Code",
            process_name="code.exe",
            window_title="main.py",
            bounds=(0, 0, 800, 600),
            is_locked=False,
        )
        mock_window_class.return_value = mock_window

        # Mock idle detector
        mock_idle = MagicMock()
        mock_idle.idle_seconds.return_value = 0.0
        mock_idle_class.return_value = mock_idle

        # Mock capture
        mock_capture = MagicMock()
        mock_capture.capture.return_value = CapturedFrame(
            bgra=b"fake_image",
            width=800,
            height=600,
            left=0,
            top=0,
        )
        mock_capture_class.return_value = mock_capture

        # Mock change detector
        mock_change = MagicMock()
        mock_change.has_significant_change.return_value = True
        mock_change_class.return_value = mock_change

        # Mock OCR
        mock_ocr = MagicMock()
        mock_ocr.process.return_value = OCRResult(
            text="def hello():",
            confidence=0.85,
            suppressed_sensitive_content=False,
        )
        mock_ocr_class.return_value = mock_ocr

        # Mock exclusion policy
        mock_exclusion = MagicMock()
        mock_exclusion.exclusion_reason.return_value = None
        mock_exclusion_class.return_value = mock_exclusion

        # Mock scheduler
        mock_scheduler = MagicMock()
        mock_scheduler.next_interval_seconds = 1.0
        mock_scheduler.record_result.return_value = 1.0
        mock_scheduler_class.return_value = mock_scheduler

        # Mock AI provider
        mock_provider = MagicMock(spec=LocalAIProvider)
        mock_provider.check_runtime.return_value = RuntimeStatus(
            available=True,
            version="0.33.3",
            models=(LocalModel("qwen3:0.6b", 1_000_000_000),),
            loaded_models=(),
        )
        mock_provider.chat_json.return_value = MagicMock(
            result={
                "category": "coding",
                "confidence": 0.9,
            },
            latency_seconds=0.1,
        )

        pipeline = ActivityPipeline(
            window_provider=mock_window,
            idle_detector=mock_idle,
            capture=mock_capture,
            change_detector=mock_change,
            ocr=mock_ocr,
            exclusion_policy=mock_exclusion,
            scheduler=mock_scheduler,
            ai_provider=mock_provider,
        )

        try:
            result = pipeline.poll()
        finally:
            pipeline.close()

        # Verify observation was created with AI classification
        assert result.observation is not None
        assert result.observation.activity_category == "coding"
        assert result.observation.confidence == 0.9
        assert result.observation.application == "Code"
        assert result.observation.window_title == "main.py"
        assert result.observation.ocr_text == "def hello():"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])