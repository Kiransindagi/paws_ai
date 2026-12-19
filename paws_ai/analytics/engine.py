"""Productivity analytics engine - computes metrics from stored activity observations.

All computations are deterministic and based on SQLite-stored observations.
No AI generation happens here; this module provides the factual foundation
that the AI summary generator uses as context.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Sequence

from paws_ai.monitoring.database import ActivityStore
from paws_ai.monitoring.models import ActivityObservation


@dataclass(frozen=True)
class WorkSession:
    """A continuous period of focused activity."""
    category: str
    started_at: datetime
    ended_at: datetime
    duration_seconds: float
    observation_count: int


@dataclass(frozen=True)
class ContextSwitch:
    """A transition between different applications."""
    from_application: str
    to_application: str
    at_time: datetime
    was_productive: bool


@dataclass(frozen=True)
class IdlePeriod:
    """An extended period of user inactivity."""
    started_at: datetime
    ended_at: datetime
    duration_seconds: float


@dataclass(frozen=True)
class DailyAnalytics:
    """Complete analytics for a single day."""
    summary_date: date
    total_monitored_seconds: float
    total_active_seconds: float
    total_idle_seconds: float
    productive_seconds: float
    unproductive_seconds: float
    neutral_seconds: float
    category_durations: dict[str, float]
    work_sessions: list[WorkSession]
    context_switches: list[ContextSwitch]
    idle_periods: list[IdlePeriod]
    productivity_trend: float  # -1.0 to 1.0, rolling 7-day change
    distraction_score: float  # 0.0 to 1.0


@dataclass(frozen=True)
class RollingHistory:
    """Rolling productivity history for trend analysis."""
    days: list[DailyAnalytics]
    average_productive_hours: float
    average_active_hours: float
    most_productive_category: str | None
    most_distracting_category: str | None
    peak_productive_hour: int | None  # 0-23


# Productive category definitions - NOT hardcoded assumptions about apps
# These are based on the ActivityCategory enum from intelligence/models.py
_PRODUCTIVE_CATEGORIES = frozenset({
    "coding",
    "learning",
    "data_science",
    "research",
    "job_search",
    "analysis",
    "writing",
    "creative",
})

_UNPRODUCTIVE_CATEGORIES = frozenset({
    "entertainment",
    "browsing",
})

_NEUTRAL_CATEGORIES = frozenset({
    "communication",
    "administrative",
    "data_entry",
    "reading",
})

# All valid categories from the pipeline
_ALL_CATEGORIES = _PRODUCTIVE_CATEGORIES | _UNPRODUCTIVE_CATEGORIES | _NEUTRAL_CATEGORIES | {"unclassified", "unknown"}


def _classify_productivity(category: str) -> str:
    """Classify a category as productive, unproductive, or neutral."""
    if category in _PRODUCTIVE_CATEGORIES:
        return "productive"
    if category in _UNPRODUCTIVE_CATEGORIES:
        return "unproductive"
    if category in _NEUTRAL_CATEGORIES:
        return "neutral"
    return "neutral"  # unclassified/unknown treated as neutral


def _is_idle_observation(obs: ActivityObservation) -> bool:
    return obs.is_idle


def _get_category_duration(obs: ActivityObservation) -> tuple[str, float]:
    """Get the category and duration for an observation."""
    return obs.activity_category, obs.duration_seconds


def compute_daily_analytics(
    summary_date: date,
    observations: Sequence[ActivityObservation],
    previous_days: Sequence[DailyAnalytics] | None = None,
) -> DailyAnalytics:
    """Compute complete analytics for a single day from raw observations."""
    if not observations:
        return DailyAnalytics(
            summary_date=summary_date,
            total_monitored_seconds=0.0,
            total_active_seconds=0.0,
            total_idle_seconds=0.0,
            productive_seconds=0.0,
            unproductive_seconds=0.0,
            neutral_seconds=0.0,
            category_durations={},
            work_sessions=[],
            context_switches=[],
            idle_periods=[],
            productivity_trend=0.0,
            distraction_score=0.0,
        )

    # Sort observations by time
    sorted_obs = sorted(observations, key=lambda o: o.observed_at)

    # Total time
    total_monitored = sum(o.duration_seconds for o in sorted_obs)
    total_active = sum(o.duration_seconds for o in sorted_obs if not o.is_idle)
    total_idle = sum(o.duration_seconds for o in sorted_obs if o.is_idle)

    # Category durations (active only)
    category_durations: dict[str, float] = defaultdict(float)
    productive_seconds = 0.0
    unproductive_seconds = 0.0
    neutral_seconds = 0.0

    for obs in sorted_obs:
        if obs.is_idle:
            continue
        cat = obs.activity_category
        dur = obs.duration_seconds
        category_durations[cat] += dur

        classification = _classify_productivity(cat)
        if classification == "productive":
            productive_seconds += dur
        elif classification == "unproductive":
            unproductive_seconds += dur
        else:
            neutral_seconds += dur

    # Work sessions: consecutive observations of same productive category
    work_sessions = _extract_work_sessions(sorted_obs)

    # Context switches: application changes
    context_switches = _extract_context_switches(sorted_obs)

    # Idle periods: extended idle sequences
    idle_periods = _extract_idle_periods(sorted_obs)

    # Productivity trend (7-day rolling)
    productivity_trend = _compute_productivity_trend(
        summary_date, productive_seconds, total_active, previous_days
    )

    # Distraction score
    distraction_score = _compute_distraction_score(
        unproductive_seconds, total_active, context_switches
    )

    return DailyAnalytics(
        summary_date=summary_date,
        total_monitored_seconds=total_monitored,
        total_active_seconds=total_active,
        total_idle_seconds=total_idle,
        productive_seconds=productive_seconds,
        unproductive_seconds=unproductive_seconds,
        neutral_seconds=neutral_seconds,
        category_durations=dict(category_durations),
        work_sessions=work_sessions,
        context_switches=context_switches,
        idle_periods=idle_periods,
        productivity_trend=productivity_trend,
        distraction_score=distraction_score,
    )


def _extract_work_sessions(observations: Sequence[ActivityObservation]) -> list[WorkSession]:
    """Extract continuous work sessions from observations."""
    sessions: list[WorkSession] = []
    current_session: list[ActivityObservation] = []

    for obs in observations:
        if obs.is_idle:
            if current_session:
                sessions.append(_build_session(current_session))
                current_session = []
            continue

        cat_classification = _classify_productivity(obs.activity_category)
        if cat_classification != "productive":
            if current_session:
                sessions.append(_build_session(current_session))
                current_session = []
            continue

        # This is a productive observation
        if not current_session:
            current_session.append(obs)
        else:
            # Check if same category (allow continuation)
            if current_session[-1].activity_category == obs.activity_category:
                current_session.append(obs)
            else:
                # Category changed - end previous, start new
                sessions.append(_build_session(current_session))
                current_session = [obs]

    if current_session:
        sessions.append(_build_session(current_session))

    # Filter: only sessions >= 3 observations (matching analyzer minimum)
    return [s for s in sessions if s.observation_count >= 3]


def _build_session(obs_list: list[ActivityObservation]) -> WorkSession:
    """Build a WorkSession from a list of observations."""
    return WorkSession(
        category=obs_list[0].activity_category,
        started_at=obs_list[0].observed_at,
        ended_at=obs_list[-1].observed_at,
        duration_seconds=sum(o.duration_seconds for o in obs_list),
        observation_count=len(obs_list),
    )


def _extract_context_switches(observations: Sequence[ActivityObservation]) -> list[ContextSwitch]:
    """Extract application context switches."""
    switches: list[ContextSwitch] = []
    prev_app: str | None = None
    prev_was_productive = False

    for obs in observations:
        if obs.is_idle:
            prev_app = None
            continue

        current_app = obs.application.casefold()
        if prev_app is not None and current_app != prev_app:
            was_productive = _classify_productivity(obs.activity_category) == "productive"
            switches.append(ContextSwitch(
                from_application=prev_app,
                to_application=current_app,
                at_time=obs.observed_at,
                was_productive=was_productive,
            ))
        prev_app = current_app
        prev_was_productive = _classify_productivity(obs.activity_category) == "productive"

    return switches


def _extract_idle_periods(observations: Sequence[ActivityObservation]) -> list[IdlePeriod]:
    """Extract extended idle periods (>= 2 minutes)."""
    periods: list[IdlePeriod] = []
    idle_start: datetime | None = None
    idle_accumulated = 0.0

    for obs in observations:
        if obs.is_idle:
            if idle_start is None:
                idle_start = obs.observed_at
            idle_accumulated += obs.duration_seconds
        else:
            if idle_start is not None and idle_accumulated >= 120:  # 2 minutes
                periods.append(IdlePeriod(
                    started_at=idle_start,
                    ended_at=obs.observed_at,
                    duration_seconds=idle_accumulated,
                ))
            idle_start = None
            idle_accumulated = 0.0

    # Handle trailing idle
    if idle_start is not None and idle_accumulated >= 120:
        last_obs = observations[-1]
        periods.append(IdlePeriod(
            started_at=idle_start,
            ended_at=last_obs.observed_at,
            duration_seconds=idle_accumulated,
        ))

    return periods


def _compute_productivity_trend(
    summary_date: date,
    today_productive: float,
    today_active: float,
    previous_days: Sequence[DailyAnalytics] | None,
) -> float:
    """Compute 7-day rolling productivity trend (-1.0 to 1.0)."""
    if today_active <= 0:
        return 0.0

    today_ratio = today_productive / today_active

    if not previous_days:
        return 0.0

    # Get last 7 days before today
    recent = [d for d in previous_days if d.summary_date < summary_date][-7:]
    if len(recent) < 2:
        return 0.0

    # Average of previous days
    prev_ratios = [d.productive_seconds / d.total_active_seconds for d in recent if d.total_active_seconds > 0]
    if not prev_ratios:
        return 0.0

    avg_prev = sum(prev_ratios) / len(prev_ratios)

    # Trend as difference, clamped
    trend = today_ratio - avg_prev
    return max(-1.0, min(1.0, trend * 2))  # Scale and clamp


def _compute_distraction_score(
    unproductive_seconds: float,
    total_active_seconds: float,
    context_switches: list[ContextSwitch],
) -> float:
    """Compute distraction score (0.0 to 1.0)."""
    if total_active_seconds <= 0:
        return 0.0

    # Base score from unproductive time ratio
    time_score = unproductive_seconds / total_active_seconds

    # Penalty for frequent context switching
    switch_penalty = min(len(context_switches) / 50.0, 0.3)  # Cap at 0.3

    # Combine
    score = time_score * 0.7 + switch_penalty * 0.3
    return max(0.0, min(1.0, score))


def compute_rolling_history(
    store: ActivityStore,
    end_date: date,
    days_back: int = 40,
) -> RollingHistory:
    """Compute rolling productivity history from the database."""
    daily_analytics: list[DailyAnalytics] = []

    for i in range(days_back):
        summary_date = end_date - timedelta(days=i)
        if store.has_daily_summary(summary_date):
            observations = store.observations_for_date(summary_date)
            analytics = compute_daily_analytics(summary_date, observations, daily_analytics)
            daily_analytics.append(analytics)

    if not daily_analytics:
        return RollingHistory(
            days=[],
            average_productive_hours=0.0,
            average_active_hours=0.0,
            most_productive_category=None,
            most_distracting_category=None,
            peak_productive_hour=None,
        )

    # Reverse to chronological order
    daily_analytics.reverse()

    # Compute averages
    avg_productive = sum(d.productive_seconds for d in daily_analytics) / len(daily_analytics) / 3600
    avg_active = sum(d.total_active_seconds for d in daily_analytics) / len(daily_analytics) / 3600

    # Most productive/distracting categories
    cat_productive: dict[str, float] = defaultdict(float)
    cat_unproductive: dict[str, float] = defaultdict(float)

    for d in daily_analytics:
        for cat, dur in d.category_durations.items():
            classification = _classify_productivity(cat)
            if classification == "productive":
                cat_productive[cat] += dur
            elif classification == "unproductive":
                cat_unproductive[cat] += dur

    most_productive = max(cat_productive.items(), key=lambda x: x[1], default=(None, 0))[0]
    most_distracting = max(cat_unproductive.items(), key=lambda x: x[1], default=(None, 0))[0]

    # Peak productive hour
    hour_productive: dict[int, float] = defaultdict(float)
    for d in daily_analytics:
        for obs in d.work_sessions:  # Use work sessions as proxy
            hour = obs.started_at.hour
            hour_productive[hour] += obs.duration_seconds

    peak_hour = max(hour_productive.items(), key=lambda x: x[1], default=(None, 0))[0]

    return RollingHistory(
        days=daily_analytics,
        average_productive_hours=avg_productive,
        average_active_hours=avg_active,
        most_productive_category=most_productive,
        most_distracting_category=most_distracting,
        peak_productive_hour=peak_hour,
    )


def generate_analytics_report(
    store: ActivityStore,
    summary_date: date,
    rolling_history: RollingHistory | None = None,
) -> str:
    """Generate a human-readable analytics report for a day."""
    if not store.has_daily_summary(summary_date):
        return f"No data available for {summary_date.isoformat()}"

    observations = store.observations_for_date(summary_date)
    if rolling_history is None:
        rolling_history = compute_rolling_history(store, summary_date)

    analytics = compute_daily_analytics(summary_date, observations, rolling_history.days)

    lines = [
        f"=== Productivity Analytics: {summary_date.isoformat()} ===",
        "",
        f"Total Monitored: {format_duration(analytics.total_monitored_seconds)}",
        f"Active: {format_duration(analytics.total_active_seconds)}",
        f"Idle: {format_duration(analytics.total_idle_seconds)}",
        "",
        f"Productive: {format_duration(analytics.productive_seconds)} ({analytics.productive_seconds/max(1,analytics.total_active_seconds)*100:.1f}%)",
        f"Neutral: {format_duration(analytics.neutral_seconds)}",
        f"Unproductive: {format_duration(analytics.unproductive_seconds)} ({analytics.unproductive_seconds/max(1,analytics.total_active_seconds)*100:.1f}%)",
        "",
        "Category Breakdown:",
    ]

    for cat, dur in sorted(analytics.category_durations.items(), key=lambda x: -x[1]):
        pct = dur / max(1, analytics.total_active_seconds) * 100
        classification = _classify_productivity(cat)
        marker = "✓" if classification == "productive" else "✗" if classification == "unproductive" else "·"
        lines.append(f"  {marker} {cat}: {format_duration(dur)} ({pct:.1f}%)")

    if analytics.work_sessions:
        lines.append("")
        lines.append("Work Sessions:")
        for ws in analytics.work_sessions:
            lines.append(f"  {ws.category}: {format_duration(ws.duration_seconds)} ({ws.observation_count} obs)")

    if analytics.context_switches:
        lines.append("")
        lines.append(f"Context Switches: {len(analytics.context_switches)}")
        # Show top 5
        for cs in analytics.context_switches[:5]:
            marker = "→" if cs.was_productive else "↗"
            lines.append(f"  {marker} {cs.from_application} → {cs.to_application} at {cs.at_time.strftime('%H:%M')}")

    if analytics.idle_periods:
        lines.append("")
        lines.append("Extended Idle Periods:")
        for ip in analytics.idle_periods:
            lines.append(f"  {ip.started_at.strftime('%H:%M')} - {ip.ended_at.strftime('%H:%M')} ({format_duration(ip.duration_seconds)})")

    lines.append("")
    lines.append(f"Productivity Trend (7-day): {analytics.productivity_trend:+.2f}")
    lines.append(f"Distraction Score: {analytics.distraction_score:.2f}")

    if rolling_history.days:
        lines.append("")
        lines.append("Rolling History (last 40 days):")
        lines.append(f"  Avg Productive: {rolling_history.average_productive_hours:.1f}h/day")
        lines.append(f"  Avg Active: {rolling_history.average_active_hours:.1f}h/day")
        if rolling_history.most_productive_category:
            lines.append(f"  Top Productive Category: {rolling_history.most_productive_category}")
        if rolling_history.most_distracting_category:
            lines.append(f"  Top Distraction: {rolling_history.most_distracting_category}")
        if rolling_history.peak_productive_hour is not None:
            lines.append(f"  Peak Productive Hour: {rolling_history.peak_productive_hour}:00")

    return "\n".join(lines)


def format_duration(seconds: float) -> str:
    total = int(max(0.0, seconds))
    hours, remainder = divmod(total, 3600)
    minutes = remainder // 60
    if hours:
        return f"{hours}h {minutes:02d}m"
    return f"{minutes}m"


class AnalyticsEngine:
    """High-level analytics engine for the dashboard and summaries."""

    def __init__(self, store: ActivityStore) -> None:
        self._store = store

    def get_today_analytics(self, today: date) -> DailyAnalytics | None:
        if not self._store.has_daily_summary(today):
            return None
        observations = self._store.observations_for_date(today)
        rolling = self.get_rolling_history(today)
        return compute_daily_analytics(today, observations, rolling.days)

    def get_rolling_history(self, end_date: date, days_back: int = 40) -> RollingHistory:
        return compute_rolling_history(self._store, end_date, days_back)

    def get_analytics_for_date(self, summary_date: date) -> DailyAnalytics | None:
        if not self._store.has_daily_summary(summary_date):
            return None
        observations = self._store.observations_for_date(summary_date)
        rolling = self.get_rolling_history(summary_date)
        return compute_daily_analytics(summary_date, observations, rolling.days)

    def get_recent_analytics(self, today: date, days: int = 14) -> list[DailyAnalytics]:
        result: list[DailyAnalytics] = []
        rolling = self.get_rolling_history(today)
        for d in reversed(rolling.days):
            if len(result) >= days:
                break
            result.append(d)
        return result

    def get_category_trend(self, today: date, category: str, days: int = 14) -> list[tuple[date, float]]:
        """Get daily duration for a specific category over recent days."""
        result: list[tuple[date, float]] = []
        rolling = self.get_rolling_history(today)
        for d in reversed(rolling.days[-days:]):
            result.append((d.summary_date, d.category_durations.get(category, 0.0)))
        return result

    def get_productivity_trend(self, today: date, days: int = 14) -> list[tuple[date, float]]:
        """Get daily productive ratio over recent days."""
        result: list[tuple[date, float]] = []
        rolling = self.get_rolling_history(today)
        for d in reversed(rolling.days[-days:]):
            ratio = d.productive_seconds / max(1, d.total_active_seconds)
            result.append((d.summary_date, ratio))
        return result