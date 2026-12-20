"""Read-only data access for the dashboard.

Every value comes from SQLite or live application state. Nothing here invents
statistics, and empty results are reported as empty, not filled with defaults.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from paws_ai.intelligence.analytics.engine import (
    AnalyticsEngine,
    DailyAnalytics,
    analytics_from_summary_payload,
)
from paws_ai.storage.database import ActivityStore
from paws_ai.core.taxonomy import normalize_stored_category


@dataclass(frozen=True)
class DaySnapshot:
    summary_date: date
    active_seconds: float
    idle_seconds: float
    category_seconds: dict[str, float]
    ai_status: str
    recommendations: dict[str, list[str]]
    model_name: str | None
    # Analytics fields
    productive_seconds: float = 0.0
    unproductive_seconds: float = 0.0
    neutral_seconds: float = 0.0
    work_sessions: list[dict] = field(default_factory=list)
    context_switch_count: int = 0
    idle_periods: list[dict] = field(default_factory=list)
    productivity_trend: float = 0.0
    distraction_score: float = 0.0
    source: str = "summary"


@dataclass(frozen=True)
class DashboardSnapshot:
    today: DaySnapshot | None
    recent_days: list[DaySnapshot] = field(default_factory=list)
    detail_observation_count: int = 0
    database_path: Path | None = None


_RECOMMENDATION_KEYS = (
    "achievements",
    "potential_distractions",
    "productivity_patterns",
    "improvement_suggestions",
    "priorities_for_tomorrow",
)


def _snapshot_from_payload(
    day: date, payload: dict[str, object], analytics_engine: AnalyticsEngine | None = None
) -> DaySnapshot:
    recommendations = {
        key: [str(item) for item in payload.get(key, [])]
        if isinstance(payload.get(key), list)
        else []
        for key in _RECOMMENDATION_KEYS
    }
    model = payload.get("ai_summary_model")
    derived = analytics_from_summary_payload(day, payload)

    return DaySnapshot(
        summary_date=day,
        active_seconds=float(payload.get("total_active_computer_usage_seconds", 0.0)),
        idle_seconds=float(payload.get("total_idle_seconds", 0.0)),
        category_seconds=dict(derived.category_durations),
        ai_status=str(payload.get("ai_summary_status", "not_recorded")),
        recommendations=recommendations,
        model_name=str(model) if isinstance(model, str) else None,
        productive_seconds=derived.productive_seconds,
        unproductive_seconds=derived.unproductive_seconds,
        neutral_seconds=derived.neutral_seconds,
        work_sessions=[
            {
                "category": ws.category,
                "duration_seconds": ws.duration_seconds,
                "observation_count": ws.observation_count,
            }
            for ws in derived.work_sessions
        ],
        context_switch_count=derived.total_context_switches,
        idle_periods=[
            {
                "started_at": ip.started_at.isoformat(),
                "ended_at": ip.ended_at.isoformat(),
                "duration_seconds": ip.duration_seconds,
            }
            for ip in derived.idle_periods
        ],
        productivity_trend=derived.productivity_trend,
        distraction_score=derived.distraction_score,
        source="summary",
    )


def _snapshot_from_analytics(analytics: DailyAnalytics) -> DaySnapshot:
    """Build a live DaySnapshot directly from today's observations (no summary yet)."""
    return DaySnapshot(
        summary_date=analytics.summary_date,
        active_seconds=analytics.total_active_seconds,
        idle_seconds=analytics.total_idle_seconds,
        category_seconds=dict(analytics.category_durations),
        ai_status="live_today",
        recommendations={key: [] for key in _RECOMMENDATION_KEYS},
        model_name=None,
        productive_seconds=analytics.productive_seconds,
        unproductive_seconds=analytics.unproductive_seconds,
        neutral_seconds=analytics.neutral_seconds,
        work_sessions=[
            {
                "category": ws.category,
                "duration_seconds": ws.duration_seconds,
                "observation_count": ws.observation_count,
            }
            for ws in analytics.work_sessions
        ],
        context_switch_count=analytics.total_context_switches,
        idle_periods=[
            {
                "started_at": ip.started_at.isoformat(),
                "ended_at": ip.ended_at.isoformat(),
                "duration_seconds": ip.duration_seconds,
            }
            for ip in analytics.idle_periods
        ],
        productivity_trend=analytics.productivity_trend,
        distraction_score=analytics.distraction_score,
        source="live",
    )


class DashboardData:
    """Reads the activity store and returns a snapshot for the dashboard UI."""

    def __init__(self, store: ActivityStore) -> None:
        self._store = store
        self._analytics_engine = AnalyticsEngine(store)

    @property
    def store(self) -> ActivityStore:
        return self._store

    @property
    def analytics_engine(self) -> AnalyticsEngine:
        return self._analytics_engine

    def timeline(self, day: date) -> list[tuple[str, str, float, bool]]:
        """Return (local time, category, seconds, is_idle) for each stored observation."""
        return [
            (
                observation.observed_at.astimezone().strftime("%H:%M"),
                normalize_stored_category(observation.activity_category),
                observation.duration_seconds,
                observation.is_idle,
            )
            for observation in self._store.observations_for_date(day)
        ]

    def delete_day(self, summary_date: date) -> dict[str, int]:
        """Delete one day's stored data. Caller must confirm first."""
        return self._store.delete_day(summary_date)

    def delete_all_local_data(self) -> dict[str, int]:
        """Delete all stored observations and summaries. Caller must confirm first."""
        return self._store.delete_all_data()

    def snapshot(self, today: date, history_days: int = 14) -> DashboardSnapshot:
        self._store.initialize()
        today_payload = self._store.get_summary(today)
        if today_payload is not None:
            today_snapshot: DaySnapshot | None = _snapshot_from_payload(
                today,
                today_payload,
                self._analytics_engine,
            )
        else:
            live_analytics = self._analytics_engine.get_today_analytics(today)
            today_snapshot = (
                _snapshot_from_analytics(live_analytics)
                if live_analytics is not None
                else None
            )
        recent: list[DaySnapshot] = []
        for summary_date in self._store.list_summary_dates(history_days):
            payload = self._store.get_summary(summary_date)
            if payload is not None:
                recent.append(_snapshot_from_payload(summary_date, payload, self._analytics_engine))
        return DashboardSnapshot(
            today=today_snapshot,
            recent_days=recent,
            detail_observation_count=self._store.observation_count(),
            database_path=self._store.path,
        )

    def get_analytics_for_date(self, summary_date: date):
        """Get full analytics for a specific date."""
        return self._analytics_engine.get_analytics_for_date(summary_date)

    def get_category_trend(self, today: date, category: str, days: int = 14) -> list[tuple[date, float]]:
        """Get daily duration for a specific category over recent days."""
        return self._analytics_engine.get_category_trend(today, category, days)

    def get_productivity_trend(self, today: date, days: int = 14) -> list[tuple[date, float]]:
        """Get daily productive ratio over recent days."""
        return self._analytics_engine.get_productivity_trend(today, days)

    def get_rolling_history(self, end_date: date, days_back: int = 40):
        """Get rolling productivity history."""
        return self._analytics_engine.get_rolling_history(end_date, days_back)
