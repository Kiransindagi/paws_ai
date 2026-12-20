"""Tests for the productivity analytics engine."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from paws_ai.intelligence.analytics.engine import (
    AnalyticsEngine,
    ContextSwitch,
    compute_daily_analytics,
    compute_rolling_history,
    format_duration,
)
from paws_ai.monitoring.models import ActivityObservation
from paws_ai.storage.database import ActivityStore


class TestFormatDuration:
    def test_formats_minutes(self) -> None:
        assert format_duration(300) == "5m"
        assert format_duration(60) == "1m"

    def test_formats_hours(self) -> None:
        assert format_duration(3600) == "1h 00m"
        assert format_duration(7200) == "2h 00m"
        assert format_duration(3900) == "1h 05m"

    def test_clamps_negative(self) -> None:
        assert format_duration(-100) == "0m"


class TestAnalyticsClassification:
    def test_productive_categories(self) -> None:
        from paws_ai.intelligence.analytics.engine import _classify_productivity

        assert _classify_productivity("coding") == "productive"
        assert _classify_productivity("learning") == "productive"
        assert _classify_productivity("analysis") == "productive"
        assert _classify_productivity("writing") == "productive"

    def test_unproductive_categories(self) -> None:
        from paws_ai.intelligence.analytics.engine import _classify_productivity

        assert _classify_productivity("entertainment") == "unproductive"
        assert _classify_productivity("social_media") == "unproductive"

    def test_neutral_categories(self) -> None:
        from paws_ai.intelligence.analytics.engine import _classify_productivity

        assert _classify_productivity("communication") == "neutral"
        assert _classify_productivity("administrative") == "neutral"
        assert _classify_productivity("data_entry") == "neutral"
        assert _classify_productivity("browsing") == "neutral"
        assert _classify_productivity("meetings") == "neutral"
        assert _classify_productivity("idle") == "neutral"

    def test_unknown_is_neutral(self) -> None:
        from paws_ai.intelligence.analytics.engine import _classify_productivity

        assert _classify_productivity("unclassified") == "neutral"
        assert _classify_productivity("unknown") == "neutral"
        assert _classify_productivity("random") == "neutral"


class TestComputeDailyAnalytics:
    @pytest.fixture
    def sample_observations(self) -> list[ActivityObservation]:
        base = datetime.now(UTC).replace(microsecond=0)
        return [
            ActivityObservation(
                observed_at=base,
                application="Code",
                process_name="code.exe",
                window_title="main.py",
                ocr_text="def hello():",
                activity_category="coding",
                confidence=0.9,
                ocr_confidence=0.8,
                duration_seconds=300,
                is_idle=False,
                screen_changed=True,
                ocr_suppressed_sensitive=False,
            ),
            ActivityObservation(
                observed_at=base + timedelta(seconds=300),
                application="Code",
                process_name="code.exe",
                window_title="main.py",
                ocr_text="def world():",
                activity_category="coding",
                confidence=0.9,
                ocr_confidence=0.8,
                duration_seconds=300,
                is_idle=False,
                screen_changed=False,
                ocr_suppressed_sensitive=False,
            ),
            ActivityObservation(
                observed_at=base + timedelta(seconds=600),
                application="Chrome",
                process_name="chrome.exe",
                window_title="YouTube",
                ocr_text="video playing",
                activity_category="entertainment",
                confidence=0.8,
                ocr_confidence=0.7,
                duration_seconds=200,
                is_idle=False,
                screen_changed=True,
                ocr_suppressed_sensitive=False,
            ),
            ActivityObservation(
                observed_at=base + timedelta(seconds=800),
                application="Chrome",
                process_name="chrome.exe",
                window_title="YouTube",
                ocr_text="video playing",
                activity_category="entertainment",
                confidence=0.8,
                ocr_confidence=0.7,
                duration_seconds=200,
                is_idle=False,
                screen_changed=False,
                ocr_suppressed_sensitive=False,
            ),
            ActivityObservation(
                observed_at=base + timedelta(seconds=1000),
                application="Code",
                process_name="code.exe",
                window_title="test.py",
                ocr_text="test code",
                activity_category="coding",
                confidence=0.9,
                ocr_confidence=0.8,
                duration_seconds=300,
                is_idle=False,
                screen_changed=True,
                ocr_suppressed_sensitive=False,
            ),
            ActivityObservation(
                observed_at=base + timedelta(seconds=1300),
                application="",
                process_name="",
                window_title="",
                ocr_text=None,
                activity_category="unclassified",
                confidence=0.0,
                ocr_confidence=0.0,
                duration_seconds=600,
                is_idle=True,
                screen_changed=False,
                ocr_suppressed_sensitive=False,
            ),
        ]

    def test_computes_totals(self, sample_observations) -> None:
        today = date.today()
        analytics = compute_daily_analytics(today, sample_observations)

        assert analytics.total_monitored_seconds == 1900
        assert analytics.total_active_seconds == 1300
        assert analytics.total_idle_seconds == 600

    def test_computes_category_durations(self, sample_observations) -> None:
        today = date.today()
        analytics = compute_daily_analytics(today, sample_observations)

        assert analytics.category_durations["coding"] == 900
        assert analytics.category_durations["entertainment"] == 400

    def test_computes_productive_unproductive_neutral(self, sample_observations) -> None:
        today = date.today()
        analytics = compute_daily_analytics(today, sample_observations)

        # coding = productive (900), entertainment = unproductive (400)
        assert analytics.productive_seconds == 900
        assert analytics.unproductive_seconds == 400
        assert analytics.neutral_seconds == 0

    def test_extracts_work_sessions(self, sample_observations) -> None:
        today = date.today()
        analytics = compute_daily_analytics(today, sample_observations)

        # 2 coding obs in first group and 1 in second (both < 3 min minimum).
        # Actually first session has 2, second has 1 - both < 3, so no sessions
        assert len(analytics.work_sessions) == 0

    def test_extracts_work_sessions_min_3(self) -> None:
        base = datetime.now(UTC).replace(microsecond=0)
        obs = [
            ActivityObservation(
                observed_at=base + timedelta(seconds=i * 60),
                application="Code",
                process_name="code.exe",
                window_title=f"file{i}.py",
                ocr_text="code",
                activity_category="coding",
                confidence=0.9,
                ocr_confidence=0.8,
                duration_seconds=60,
                is_idle=False,
                screen_changed=i == 0,
                ocr_suppressed_sensitive=False,
            )
            for i in range(5)
        ]
        today = date.today()
        analytics = compute_daily_analytics(today, obs)

        assert len(analytics.work_sessions) == 1
        assert analytics.work_sessions[0].observation_count == 5
        assert analytics.work_sessions[0].category == "coding"

    def test_extracts_context_switches(self, sample_observations) -> None:
        today = date.today()
        analytics = compute_daily_analytics(today, sample_observations)

        # Should detect Code -> Chrome -> Code switches
        assert len(analytics.context_switches) == 2

    def test_extracts_idle_periods(self, sample_observations) -> None:
        today = date.today()
        analytics = compute_daily_analytics(today, sample_observations)

        # One idle period of 600 seconds (10 min)
        assert len(analytics.idle_periods) == 1
        assert analytics.idle_periods[0].duration_seconds == 600

    def test_empty_observations(self) -> None:
        today = date.today()
        analytics = compute_daily_analytics(today, [])

        assert analytics.total_monitored_seconds == 0
        assert analytics.total_active_seconds == 0
        assert analytics.total_idle_seconds == 0
        assert analytics.work_sessions == []
        assert analytics.context_switches == []
        assert analytics.idle_periods == []


class TestComputeRollingHistory:
    @pytest.fixture
    def temp_db(self, tmp_path: Path) -> ActivityStore:
        db_path = tmp_path / "test_analytics.db"
        store = ActivityStore(db_path)
        store.initialize()
        return store

    def _add_day(self, store: ActivityStore, day: date, obs: list[ActivityObservation]) -> None:
        for o in obs:
            store.add_observation(o)
        # Create a minimal summary so has_daily_summary returns True
        from paws_ai.intelligence.summaries.builder import build_daily_summary

        summary = build_daily_summary(day, obs, datetime.now(UTC))
        store.commit_daily_summary(summary)

    def test_computes_rolling_history(self, temp_db: ActivityStore) -> None:
        today = date.today()
        base = datetime.now(UTC).replace(microsecond=0)

        # Add 3 days of data
        for i in range(3):
            day = today - timedelta(days=i)
            obs = [
                ActivityObservation(
                    observed_at=base - timedelta(days=i),
                    application="Code",
                    process_name="code.exe",
                    window_title="main.py",
                    ocr_text="code",
                    activity_category="coding",
                    confidence=0.9,
                    ocr_confidence=0.8,
                    duration_seconds=3600,
                    is_idle=False,
                    screen_changed=True,
                    ocr_suppressed_sensitive=False,
                )
            ]
            self._add_day(temp_db, day, obs)

        history = compute_rolling_history(temp_db, today, days_back=7)

        assert len(history.days) == 3
        assert history.average_productive_hours == 1.0  # 3600s = 1h
        assert history.most_productive_category == "coding"

    def test_empty_database(self, temp_db: ActivityStore) -> None:
        today = date.today()
        history = compute_rolling_history(temp_db, today)

        assert history.days == []
        assert history.average_productive_hours == 0.0


class TestAnalyticsEngine:
    @pytest.fixture
    def temp_db(self, tmp_path: Path) -> ActivityStore:
        db_path = tmp_path / "test_analytics.db"
        store = ActivityStore(db_path)
        store.initialize()
        return store

    def _add_day(self, store: ActivityStore, day: date, obs: list[ActivityObservation]) -> None:
        for o in obs:
            store.add_observation(o)
        from paws_ai.intelligence.summaries.builder import build_daily_summary

        summary = build_daily_summary(day, obs, datetime.now(UTC))
        store.commit_daily_summary(summary)

    def test_get_today_analytics(self, temp_db: ActivityStore) -> None:
        today = date.today()
        base = datetime.now(UTC).replace(microsecond=0)
        obs = [
            ActivityObservation(
                observed_at=base,
                application="Code",
                process_name="code.exe",
                window_title="main.py",
                ocr_text="code",
                activity_category="coding",
                confidence=0.9,
                ocr_confidence=0.8,
                duration_seconds=3600,
                is_idle=False,
                screen_changed=True,
                ocr_suppressed_sensitive=False,
            )
        ]
        self._add_day(temp_db, today, obs)

        engine = AnalyticsEngine(temp_db)
        analytics = engine.get_today_analytics(today)

        assert analytics is not None
        assert analytics.productive_seconds == 3600

    def test_get_analytics_for_missing_day(self, temp_db: ActivityStore) -> None:
        today = date.today()
        engine = AnalyticsEngine(temp_db)
        analytics = engine.get_today_analytics(today)

        assert analytics is None

    def test_get_category_trend(self, temp_db: ActivityStore) -> None:
        today = date.today()
        base = datetime.now(UTC).replace(microsecond=0)

        for i in range(5):
            day = today - timedelta(days=i)
            obs = [
                ActivityObservation(
                    observed_at=base - timedelta(days=i),
                    application="Code",
                    process_name="code.exe",
                    window_title="main.py",
                    ocr_text="code",
                    activity_category="coding",
                    confidence=0.9,
                    ocr_confidence=0.8,
                    duration_seconds=3600,
                    is_idle=False,
                    screen_changed=True,
                    ocr_suppressed_sensitive=False,
                )
            ]
            self._add_day(temp_db, day, obs)

        engine = AnalyticsEngine(temp_db)
        trend = engine.get_category_trend(today, "coding", days=5)

        assert len(trend) == 5
        assert all(dur == 3600 for _, dur in trend)

    def test_get_productivity_trend(self, temp_db: ActivityStore) -> None:
        today = date.today()
        base = datetime.now(UTC).replace(microsecond=0)

        for i in range(5):
            day = today - timedelta(days=i)
            obs = [
                ActivityObservation(
                    observed_at=base - timedelta(days=i),
                    application="Code",
                    process_name="code.exe",
                    window_title="main.py",
                    ocr_text="code",
                    activity_category="coding",
                    confidence=0.9,
                    ocr_confidence=0.8,
                    duration_seconds=3600,
                    is_idle=False,
                    screen_changed=True,
                    ocr_suppressed_sensitive=False,
                )
            ]
            self._add_day(temp_db, day, obs)

        engine = AnalyticsEngine(temp_db)
        trend = engine.get_productivity_trend(today, days=5)

        assert len(trend) == 5
        # All coding = 100% productive
        assert all(abs(ratio - 1.0) < 0.01 for _, ratio in trend)


class TestDistractionScore:
    def test_no_distraction(self) -> None:
        from paws_ai.intelligence.analytics.engine import _compute_distraction_score

        score = _compute_distraction_score(0.0, 3600.0, [])
        assert score == 0.0

    def test_full_distraction_time(self) -> None:
        from paws_ai.intelligence.analytics.engine import _compute_distraction_score

        score = _compute_distraction_score(3600.0, 3600.0, [])
        assert score == pytest.approx(0.7, rel=0.01)  # 0.7 * 1.0

    def test_context_switch_penalty(self) -> None:
        from paws_ai.intelligence.analytics.engine import _compute_distraction_score

        switches = [ContextSwitch("a", "b", datetime.now(), False) for _ in range(20)]
        score = _compute_distraction_score(0.0, 3600.0, switches)
        # 20/50 = 0.4, capped at 0.3, then * 0.3 = 0.09
        assert score == pytest.approx(0.09, rel=0.01)

    def test_caps_at_one(self) -> None:
        from paws_ai.intelligence.analytics.engine import _compute_distraction_score

        switches = [ContextSwitch("a", "b", datetime.now(), False) for _ in range(100)]
        score = _compute_distraction_score(3600.0, 3600.0, switches)
        assert score <= 1.0
