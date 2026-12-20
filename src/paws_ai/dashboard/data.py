"""Read-only data access and privacy-safe view models for the dashboard.

Every value comes from SQLite or live application state. Nothing here invents
statistics, and empty results are reported as empty, not filled with defaults.
Raw OCR text and sensitive window titles are never included in dashboard view
models.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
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
    _resolve_day_analytics,
    analytics_from_summary_payload,
)
from paws_ai.intelligence.coaching import CoachReport, build_coach_report
from paws_ai.intelligence.learning import LearningReport, LearningTracker
from paws_ai.monitoring.browser.models import site_display_name
from paws_ai.monitoring.capture.app_identity import resolve_application_identity
from paws_ai.monitoring.models import ActivityObservation
from paws_ai.storage.database import ActivityStore

if TYPE_CHECKING:
    from paws_ai.intelligence.memory.models import RetrievedMemory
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
    """Privacy-safe chronological activity block (never contains OCR text)."""

    time_str: str
    application: str
    category: str
    category_label: str
    productivity_bucket: str
    duration_seconds: float
    confidence: float
    is_idle: bool
    secondary_category: str | None = None
    learning_mode: str | None = None
    topic: str | None = None
    source: str = "rules"
    source_label: str = "Rule-based"
    reason: str | None = None
    evidence: str | None = None
    end_time_str: str = ""
    domain: str | None = None
    activity_label: str = ""
    browser_context_source: str = ""
    observation_count: int = 1

    @property
    def time_range_str(self) -> str:
        if self.end_time_str and self.end_time_str != self.time_str:
            return f"{self.time_str}–{self.end_time_str}"
        return self.time_str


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
    top_domains: tuple[str, ...] = ()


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
    current_website: str = ""
    current_activity: str = ""
    browser_context_source: str = ""


@dataclass(frozen=True)
class DashboardInsight:
    """Single actionable dashboard insight with explicit basis attribution."""

    title: str
    detail: str
    basis: InsightBasis
    tone: InsightTone = "neutral"
    evidence_ref: str = ""


def _friendly_app_display(application: str, process_name: str, window_title: str = "") -> str:
    app = application.strip()
    proc = process_name.strip()
    if app and not app.casefold().endswith(".exe"):
        return app
    candidate = proc or app
    if candidate:
        return resolve_application_identity(candidate, window_title=window_title)
    return "Unknown app"


def _source_label(source: str, is_idle: bool) -> str:
    if is_idle:
        return "Idle"
    normalized = source.strip().lower()
    if normalized == "local_model":
        return "Local AI"
    if normalized == "cloud_model":
        return "Cloud AI"
    if normalized == "context":
        return "Context"
    if normalized == "fallback":
        return "Fallback"
    return "Rule-based"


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
        self._learning_tracker = LearningTracker(store)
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

    def rich_timeline(
        self,
        day: date,
        *,
        observations: Sequence[ActivityObservation] | None = None,
    ) -> list[TimelineEntry]:
        """Return privacy-safe coalesced chronological blocks (zero OCR text)."""
        rows = (
            list(observations)
            if observations is not None
            else self._store.observations_for_date(day)
        )
        if not rows:
            return []

        entries: list[TimelineEntry] = []
        group: list[ActivityObservation] = []
        group_key: tuple[object, ...] | None = None

        def _flush(items: list[ActivityObservation]) -> None:
            first = items[0]
            last = items[-1]
            cat = normalize_stored_category(first.activity_category)
            bucket = "idle" if first.is_idle else classify_productivity(cat)
            app = _friendly_app_display(first.application, first.process_name, first.window_title)
            src = first.classification_source.strip() or "rules"
            domain = first.domain.strip().casefold() or None
            total_dur = sum(max(0.0, float(o.duration_seconds)) for o in items)
            avg_conf = sum(max(0.0, min(1.0, float(o.confidence))) for o in items) / len(items)
            evidence_text = (
                "; ".join(tok for tok in first.classification_evidence if tok.strip())
                if first.classification_evidence
                else None
            )
            start_local = first.observed_at.astimezone()
            end_dt = last.observed_at + timedelta(seconds=max(0.0, float(last.duration_seconds)))
            end_local = end_dt.astimezone()
            end_time_str = (
                end_local.strftime("%H:%M") if (len(items) > 1 or total_dur >= 60.0) else ""
            )
            cat_lbl = "Idle" if first.is_idle else category_label(cat)
            safe_label = first.activity_label.strip() or (
                f"{site_display_name(domain)} — {cat_lbl}" if domain else ""
            )
            entries.append(
                TimelineEntry(
                    time_str=start_local.strftime("%H:%M"),
                    end_time_str=end_time_str,
                    application=app,
                    category=cat,
                    category_label="Idle" if first.is_idle else category_label(cat),
                    productivity_bucket=bucket,
                    duration_seconds=total_dur,
                    confidence=avg_conf,
                    is_idle=bool(first.is_idle),
                    secondary_category=first.secondary_category.strip() or None,
                    learning_mode=first.learning_mode.strip() or None,
                    topic=first.topic.strip() or None,
                    source=src,
                    source_label=_source_label(src, bool(first.is_idle)),
                    reason=first.classification_reason.strip() or None,
                    evidence=evidence_text,
                    domain=domain,
                    activity_label=safe_label,
                    browser_context_source=first.browser_context_source.strip(),
                    observation_count=len(items),
                )
            )

        for obs in rows:
            cat = normalize_stored_category(obs.activity_category)
            app = _friendly_app_display(obs.application, obs.process_name, obs.window_title)
            key: tuple[object, ...] = (
                app.casefold(),
                obs.domain.strip().casefold(),
                cat,
                obs.secondary_category.strip().casefold(),
                obs.learning_mode.strip().casefold(),
                obs.topic.strip().casefold(),
                bool(obs.is_idle),
                obs.classification_source.strip().casefold(),
                obs.activity_label.strip().casefold(),
            )
            if group and key == group_key:
                gap = (obs.observed_at - group[-1].observed_at).total_seconds()
                max_gap = max(120.0, max(0.0, float(group[-1].duration_seconds)) + 60.0)
                if 0.0 <= gap <= max_gap:
                    group.append(obs)
                    continue
            if group:
                _flush(group)
            group = [obs]
            group_key = key

        if group:
            _flush(group)
        return entries

    def app_breakdown(
        self,
        day: date,
        *,
        observations: Sequence[ActivityObservation] | None = None,
    ) -> list[AppUsageSummary]:
        """Aggregate active duration per app using observed category evidence only."""
        totals: dict[str, dict[str, float]] = {}
        cat_seconds: dict[str, defaultdict[str, float]] = {}
        domain_seconds: dict[str, defaultdict[str, float]] = {}
        counts: defaultdict[str, int] = defaultdict(int)

        rows = observations if observations is not None else self._store.observations_for_date(day)
        for obs in rows:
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
            dom = obs.domain.strip().casefold()
            if dom:
                domain_seconds.setdefault(app, defaultdict(float))[dom] += dur
            counts[app] += 1

        summaries: list[AppUsageSummary] = []
        for app, stats in totals.items():
            dominant = max(cat_seconds[app].items(), key=lambda item: item[1])[0]
            top_doms = tuple(
                dom
                for dom, _sec in sorted(
                    domain_seconds.get(app, {}).items(),
                    key=lambda item: -item[1],
                )[:3]
            )
            summaries.append(
                AppUsageSummary(
                    application=app,
                    total_seconds=stats["total"],
                    productive_seconds=stats["productive"],
                    neutral_seconds=stats["neutral"],
                    unproductive_seconds=stats["unproductive"],
                    dominant_category=dominant,
                    observation_count=counts[app],
                    top_domains=top_doms,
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
            analytics = _resolve_day_analytics(self._store, day, None)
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
        *,
        observations: Sequence[ActivityObservation] | None = None,
    ) -> FocusSessionState:
        """Build privacy-safe focus session state from observed rows and analytics."""
        rows = (
            list(observations)
            if observations is not None
            else self._store.observations_for_date(day)
        )
        switches = analytics.total_context_switches if analytics is not None else 0
        if not rows:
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

        latest = rows[-1]
        latest_app = _friendly_app_display(
            latest.application, latest.process_name, latest.window_title
        )
        latest_cat = normalize_stored_category(latest.activity_category)
        latest_cat_label = "Idle" if latest.is_idle else category_label(latest_cat)

        # Accumulate contiguous trailing duration for the same app & idle state.
        session_seconds = 0.0
        for obs in reversed(rows):
            app = _friendly_app_display(obs.application, obs.process_name, obs.window_title)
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
            category_label=latest_cat_label,
            session_seconds=session_seconds,
            context_switches=switches,
            continuity_label=continuity,
            is_idle=bool(latest.is_idle),
            has_data=True,
            current_website=latest.domain.strip().casefold(),
            current_activity=latest.activity_label.strip() or latest_cat_label,
            browser_context_source=latest.browser_context_source.strip(),
        )

    def learning_report(self, day: date) -> LearningReport:
        """Compute deterministic learning breakdown and weekly consistency for ``day``."""
        return self._learning_tracker.daily_report(day)

    def coach_report(
        self,
        snapshot: DashboardSnapshot,
        analytics: DailyAnalytics | None,
        trend: list[SevenDayPoint],
        learning: LearningReport | None = None,
    ) -> CoachReport:
        """Generate a human-quality, evidence-grounded coaching report."""
        today = snapshot.today
        if today is None or today.active_seconds <= 0.0:
            return CoachReport(has_data=False)

        resolved_learning = (
            learning if learning is not None else self.learning_report(today.summary_date)
        )
        memories: list[RetrievedMemory] = []
        if self._memory_service is not None and self._memory_service.is_enabled():
            top_cats = [
                cat
                for cat, _sec in sorted(today.category_seconds.items(), key=lambda item: -item[1])[
                    :3
                ]
            ]
            query_text = ("productivity focus distraction " + " ".join(top_cats)).strip()
            try:
                memories = self._memory_service.retrieve(
                    query_text,
                    reference_date=today.summary_date - timedelta(days=1),
                    query_categories=top_cats,
                    limit=2,
                )
            except Exception:
                memories = []

        return build_coach_report(
            today,
            analytics,
            resolved_learning,
            trend=trend,
            memory_items=memories,
        )

    def build_insights(
        self,
        snapshot: DashboardSnapshot,
        analytics: DailyAnalytics | None,
        trend: list[SevenDayPoint],
        learning: LearningReport | None = None,
    ) -> list[DashboardInsight]:
        """Generate grounded insights with explicit Measured / Deterministic / Memory / AI tags."""
        report = self.coach_report(snapshot, analytics, trend, learning=learning)
        if not report.has_data:
            return []
        insights: list[DashboardInsight] = [
            DashboardInsight(
                title=item.text,
                detail=item.evidence_ref,
                basis=item.basis,
                tone=item.tone,
                evidence_ref=item.evidence_ref,
            )
            for item in report.all_items()
        ]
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
                _snapshot_from_analytics(live_analytics) if live_analytics is not None else None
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
