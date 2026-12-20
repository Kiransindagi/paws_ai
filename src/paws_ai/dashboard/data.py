"""Read-only data access and privacy-safe view models for the dashboard.

Every value comes from SQLite or live application state. Nothing here invents
statistics, and empty results are reported as empty, not filled with defaults.
Raw OCR text and sensitive window titles are never included in dashboard view
models.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from paws_ai.core.taxonomy import (
    category_label,
    classify_productivity,
    normalize_stored_category,
)
from paws_ai.intelligence.analytics.engine import (
    AnalyticsEngine,
    DailyAnalytics,
    RollingHistory,
    analytics_from_summary_payload,
)
from paws_ai.storage.database import ActivityStore

if TYPE_CHECKING:
    from paws_ai.intelligence.memory.service import SemanticMemoryService

InsightBasis = Literal["Measured", "Deterministic", "Memory", "AI"]
InsightTone = Literal["positive", "neutral", "attention"]


@dataclass(frozen=True)
class DaySnapshot:
    summary_date: date
    active_seconds: float
    idle_seconds: float
    category_seconds: dict[str, float]
    ai_status: str
    recommendations: dict[str, list[str]]
    model_name: str | None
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


@dataclass(frozen=True)
class TimelineEntry:
    """Privacy-safe chronological activity row (never contains OCR text)."""

    time_str: str
    application: str
    category: str
    category_label: str
    productivity_bucket: str
    duration_seconds: float
    confidence: float
    is_idle: bool


@dataclass(frozen=True)
class AppUsageSummary:
    """Evidence-based application usage derived from observed activity categories."""

    application: str
    total_seconds: float
    productive_seconds: float
    neutral_seconds: float
    unproductive_seconds: float
    dominant_category: str
    observation_count: int


@dataclass(frozen=True)
class SevenDayPoint:
    """One day in the 7-day productivity trend; marks missing days explicitly."""

    day: date
    label: str
    total_seconds: float
    productive_seconds: float
    unproductive_seconds: float
    neutral_seconds: float
    has_data: bool


@dataclass(frozen=True)
class FocusSessionState:
    """Current or most recent observed focus session (no OCR text)."""

    active_application: str
    category: str
    category_label: str
    session_seconds: float
    context_switches: int
    continuity_label: str
    is_idle: bool
    has_data: bool


@dataclass(frozen=True)
class DashboardInsight:
    """Single actionable dashboard insight with explicit basis attribution."""

    title: str
    detail: str
    basis: InsightBasis
    tone: InsightTone = "neutral"


_RECOMMENDATION_KEYS = (
    "achievements",
    "potential_distractions",
    "productivity_patterns",
    "improvement_suggestions",
    "priorities_for_tomorrow",
)


def _format_short_duration(seconds: float) -> str:
    total = int(max(0.0, seconds))
    hours, remainder = divmod(total, 3600)
    minutes = remainder // 60
    return f"{hours}h {minutes:02d}m" if hours else f"{minutes}m"


def _as_float(value: object, default: float = 0.0) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return default
    return default


def _snapshot_from_payload(
    day: date, payload: dict[str, object], analytics_engine: AnalyticsEngine | None = None
) -> DaySnapshot:
    del analytics_engine
    recommendations: dict[str, list[str]] = {}
    for key in _RECOMMENDATION_KEYS:
        raw_list = payload.get(key)
        recommendations[key] = (
            [str(item) for item in raw_list] if isinstance(raw_list, list) else []
        )
    model = payload.get("ai_summary_model")
    derived = analytics_from_summary_payload(day, payload)

    return DaySnapshot(
        summary_date=day,
        active_seconds=_as_float(payload.get("total_active_computer_usage_seconds"), 0.0),
        idle_seconds=_as_float(payload.get("total_idle_seconds"), 0.0),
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
    """Reads the activity store and returns snapshots and view models for the UI."""

    def __init__(
        self,
        store: ActivityStore,
        *,
        memory_service: SemanticMemoryService | None = None,
    ) -> None:
        self._store = store
        self._analytics_engine = AnalyticsEngine(store)
        self._memory_service = memory_service

    @property
    def store(self) -> ActivityStore:
        return self._store

    @property
    def analytics_engine(self) -> AnalyticsEngine:
        return self._analytics_engine

    @property
    def memory_service(self) -> SemanticMemoryService | None:
        return self._memory_service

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

    def rich_timeline(self, day: date) -> list[TimelineEntry]:
        """Return privacy-safe chronological observations (zero OCR text)."""
        entries: list[TimelineEntry] = []
        for obs in self._store.observations_for_date(day):
            cat = normalize_stored_category(obs.activity_category)
            bucket = "idle" if obs.is_idle else classify_productivity(cat)
            app = obs.application.strip() or obs.process_name.strip() or "Unknown app"
            entries.append(
                TimelineEntry(
                    time_str=obs.observed_at.astimezone().strftime("%H:%M"),
                    application=app,
                    category=cat,
                    category_label="Idle" if obs.is_idle else category_label(cat),
                    productivity_bucket=bucket,
                    duration_seconds=max(0.0, float(obs.duration_seconds)),
                    confidence=max(0.0, min(1.0, float(obs.confidence))),
                    is_idle=bool(obs.is_idle),
                )
            )
        return entries

    def app_breakdown(self, day: date) -> list[AppUsageSummary]:
        """Aggregate active duration per app using observed category evidence only."""
        totals: dict[str, dict[str, float]] = {}
        cat_seconds: dict[str, defaultdict[str, float]] = {}
        counts: defaultdict[str, int] = defaultdict(int)

        for obs in self._store.observations_for_date(day):
            if obs.is_idle:
                continue
            app = obs.application.strip() or obs.process_name.strip() or "Unknown app"
            dur = max(0.0, float(obs.duration_seconds))
            if dur <= 0.0:
                continue
            cat = normalize_stored_category(obs.activity_category)
            bucket = classify_productivity(cat)
            entry = totals.setdefault(
                app,
                {"total": 0.0, "productive": 0.0, "neutral": 0.0, "unproductive": 0.0},
            )
            entry["total"] += dur
            if bucket == "productive":
                entry["productive"] += dur
            elif bucket == "unproductive":
                entry["unproductive"] += dur
            else:
                entry["neutral"] += dur
            cat_seconds.setdefault(app, defaultdict(float))[cat] += dur
            counts[app] += 1

        summaries: list[AppUsageSummary] = []
        for app, stats in totals.items():
            dominant = max(cat_seconds[app].items(), key=lambda item: item[1])[0]
            summaries.append(
                AppUsageSummary(
                    application=app,
                    total_seconds=stats["total"],
                    productive_seconds=stats["productive"],
                    neutral_seconds=stats["neutral"],
                    unproductive_seconds=stats["unproductive"],
                    dominant_category=dominant,
                    observation_count=counts[app],
                )
            )
        summaries.sort(key=lambda item: -item.total_seconds)
        return summaries

    def seven_day_trend(self, today: date) -> list[SevenDayPoint]:
        """Return exactly 7 days ending at ``today`` with explicit missing flags."""
        points: list[SevenDayPoint] = []
        for offset in range(6, -1, -1):
            day = today - timedelta(days=offset)
            label = day.strftime("%a")
            analytics = self._analytics_engine.get_analytics_for_date(day)
            if analytics is None or (
                analytics.total_active_seconds <= 0.0 and analytics.total_idle_seconds <= 0.0
            ):
                points.append(
                    SevenDayPoint(
                        day=day,
                        label=label,
                        total_seconds=0.0,
                        productive_seconds=0.0,
                        unproductive_seconds=0.0,
                        neutral_seconds=0.0,
                        has_data=False,
                    )
                )
            else:
                points.append(
                    SevenDayPoint(
                        day=day,
                        label=label,
                        total_seconds=analytics.total_active_seconds,
                        productive_seconds=analytics.productive_seconds,
                        unproductive_seconds=analytics.unproductive_seconds,
                        neutral_seconds=analytics.neutral_seconds,
                        has_data=True,
                    )
                )
        return points

    def focus_session(
        self,
        day: date,
        analytics: DailyAnalytics | None = None,
    ) -> FocusSessionState:
        """Build privacy-safe focus session state from observed rows and analytics."""
        observations = self._store.observations_for_date(day)
        switches = analytics.total_context_switches if analytics is not None else 0
        if not observations:
            if analytics is not None and analytics.work_sessions:
                longest = max(analytics.work_sessions, key=lambda ws: ws.duration_seconds)
                return FocusSessionState(
                    active_application="From summary",
                    category=longest.category,
                    category_label=category_label(longest.category),
                    session_seconds=longest.duration_seconds,
                    context_switches=switches,
                    continuity_label=_continuity_label(longest.duration_seconds, switches),
                    is_idle=False,
                    has_data=True,
                )
            return FocusSessionState(
                active_application="No active session",
                category="unknown",
                category_label="Waiting for data",
                session_seconds=0.0,
                context_switches=0,
                continuity_label="No observations yet",
                is_idle=False,
                has_data=False,
            )

        latest = observations[-1]
        latest_app = latest.application.strip() or latest.process_name.strip() or "Unknown app"
        latest_cat = normalize_stored_category(latest.activity_category)

        # Accumulate contiguous trailing duration for the same app & idle state.
        session_seconds = 0.0
        for obs in reversed(observations):
            app = obs.application.strip() or obs.process_name.strip() or "Unknown app"
            if obs.is_idle != latest.is_idle or app != latest_app:
                break
            session_seconds += max(0.0, float(obs.duration_seconds))

        if latest.is_idle:
            continuity = "Idle break"
        else:
            continuity = _continuity_label(session_seconds, switches)

        return FocusSessionState(
            active_application=latest_app,
            category=latest_cat,
            category_label="Idle" if latest.is_idle else category_label(latest_cat),
            session_seconds=session_seconds,
            context_switches=switches,
            continuity_label=continuity,
            is_idle=bool(latest.is_idle),
            has_data=True,
        )

    def build_insights(
        self,
        snapshot: DashboardSnapshot,
        analytics: DailyAnalytics | None,
        trend: list[SevenDayPoint],
    ) -> list[DashboardInsight]:
        """Generate grounded insights with explicit Measured / Deterministic / AI tags."""
        insights: list[DashboardInsight] = []
        today = snapshot.today
        if today is None or today.active_seconds <= 0.0:
            return insights

        total_active = today.active_seconds
        productive = today.productive_seconds
        unproductive = today.unproductive_seconds
        ratio = productive / total_active if total_active > 0 else 0.0

        # Measured: top category share
        non_zero = [
            (cat, secs) for cat, secs in today.category_seconds.items() if secs > 0
        ]
        if non_zero:
            top_cat, top_secs = max(non_zero, key=lambda item: item[1])
            pct = int(round((top_secs / total_active) * 100))
            insights.append(
                DashboardInsight(
                    title=f"{category_label(top_cat)} led your active time ({pct}%)",
                    detail=(
                        f"{_format_short_duration(top_secs)} observed out of "
                        f"{_format_short_duration(total_active)} active."
                    ),
                    basis="Measured",
                    tone=(
                        "positive"
                        if classify_productivity(top_cat) == "productive"
                        else "neutral"
                    ),
                )
            )

        # Deterministic: productive vs unproductive ratio
        if productive > 0 and unproductive == 0:
            insights.append(
                DashboardInsight(
                    title=f"{int(round(ratio * 100))}% of active time was productive",
                    detail=(
                        f"{_format_short_duration(productive)} productive with no "
                        "unproductive sessions recorded today."
                    ),
                    basis="Deterministic",
                    tone="positive",
                )
            )
        elif unproductive > productive:
            insights.append(
                DashboardInsight(
                    title="Unproductive time exceeded productive work",
                    detail=(
                        f"{_format_short_duration(unproductive)} unproductive vs "
                        f"{_format_short_duration(productive)} productive today."
                    ),
                    basis="Deterministic",
                    tone="attention",
                )
            )

        # Deterministic: context switches
        switches = (
            analytics.total_context_switches
            if analytics is not None
            else today.context_switch_count
        )
        if switches >= 15:
            insights.append(
                DashboardInsight(
                    title=f"High context switching ({switches} switches)",
                    detail="Batching similar tasks may improve sustained focus continuity.",
                    basis="Deterministic",
                    tone="attention",
                )
            )

        # Deterministic: multi-day trend comparison
        populated_prev = [pt for pt in trend[:-1] if pt.has_data and pt.total_seconds > 0]
        if populated_prev:
            avg_prod = sum(pt.productive_seconds for pt in populated_prev) / len(populated_prev)
            if avg_prod > 0 and productive >= avg_prod * 1.15:
                insights.append(
                    DashboardInsight(
                        title="Productive time is ahead of your recent average",
                        detail=(
                            f"Today ({_format_short_duration(productive)}) vs "
                            f"{_format_short_duration(avg_prod)} average across "
                            f"{len(populated_prev)} tracked day(s)."
                        ),
                        basis="Deterministic",
                        tone="positive",
                    )
                )

        # Memory: optional historical context retrieved strictly when opt-in memory is enabled
        if self._memory_service is not None and self._memory_service.is_enabled():
            top_cats = [
                cat
                for cat, _sec in sorted(
                    today.category_seconds.items(), key=lambda item: -item[1]
                )[:3]
            ]
            query_text = (
                "productivity focus distraction " + " ".join(top_cats)
            ).strip()
            try:
                memories = self._memory_service.retrieve(
                    query_text,
                    reference_date=today.summary_date - timedelta(days=1),
                    query_categories=top_cats,
                    limit=2,
                )
            except Exception:
                memories = []
            for mem in memories:
                kind = mem.record.memory_type.replace("_", " ")
                insights.append(
                    DashboardInsight(
                        title=mem.record.abstract,
                        detail=(
                            f"Historical {kind} from {mem.record.memory_date.isoformat()} "
                            f"({mem.retrieval_mode})."
                        ),
                        basis="Memory",
                        tone="neutral",
                    )
                )

        # AI: include actual stored recommendation when present
        ai_status = today.ai_status
        if ai_status == "generated":
            for key in ("improvement_suggestions", "achievements", "priorities_for_tomorrow"):
                items = today.recommendations.get(key) or []
                if items:
                    insights.append(
                        DashboardInsight(
                            title=items[0],
                            detail=f"From stored AI summary ({today.model_name or 'local model'}).",
                            basis="AI",
                            tone="positive" if key == "achievements" else "neutral",
                        )
                    )
                    break

        return insights[:6]

    def monitored_dates(self, days_back: int = 60) -> set[date]:
        """Return dates that have persisted summaries or live observations."""
        dates: set[date] = set(self._store.list_summary_dates(days_back))
        today = date.today()
        if self._store.observations_for_date(today):
            dates.add(today)
        return dates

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

    def get_analytics_for_date(self, summary_date: date) -> DailyAnalytics | None:
        """Get full analytics for a specific date."""
        return self._analytics_engine.get_analytics_for_date(summary_date)

    def get_category_trend(
        self,
        today: date,
        category: str,
        days: int = 14,
    ) -> list[tuple[date, float]]:
        """Get daily duration for a specific category over recent days."""
        return self._analytics_engine.get_category_trend(today, category, days)

    def get_productivity_trend(self, today: date, days: int = 14) -> list[tuple[date, float]]:
        """Get daily productive ratio over recent days."""
        return self._analytics_engine.get_productivity_trend(today, days)

    def get_rolling_history(self, end_date: date, days_back: int = 40) -> RollingHistory:
        """Get rolling productivity history."""
        return self._analytics_engine.get_rolling_history(end_date, days_back)


def _continuity_label(session_seconds: float, context_switches: int) -> str:
    if session_seconds >= 1500 and context_switches <= 10:
        return "Deep focus"
    if session_seconds >= 600:
        return "Steady focus"
    if context_switches >= 20:
        return "Fragmented"
    return "Active session"
