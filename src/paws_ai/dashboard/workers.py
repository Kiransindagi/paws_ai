"""Background workers for dashboard operations to keep UI responsive."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal, Slot

from paws_ai.dashboard.data import (
    AppUsageSummary,
    DashboardData,
    DashboardInsight,
    DashboardSnapshot,
    DaySnapshot,
    FocusSessionState,
    SevenDayPoint,
    TimelineEntry,
)
from paws_ai.intelligence.analytics.engine import AnalyticsEngine, DailyAnalytics, RollingHistory
from paws_ai.intelligence.coaching import CoachReport
from paws_ai.intelligence.learning import LearningReport
from paws_ai.intelligence.memory.models import MemoryRecord, MemoryStatus
from paws_ai.storage.database import ActivityStore

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SnapshotResult:
    """Result of a dashboard snapshot computation."""

    snapshot: DashboardSnapshot
    today: date
    timeline: list[tuple[str, str, float, bool]] = field(default_factory=list)
    analytics: DailyAnalytics | None = None
    request_id: int = 0
    duration_ms: float = 0.0
    rich_timeline: list[TimelineEntry] = field(default_factory=list)
    app_breakdown: list[AppUsageSummary] = field(default_factory=list)
    seven_day_trend: list[SevenDayPoint] = field(default_factory=list)
    focus_session: FocusSessionState | None = None
    insights: list[DashboardInsight] = field(default_factory=list)
    monitored_dates: set[date] = field(default_factory=set)
    memory_records: list[MemoryRecord] = field(default_factory=list)
    memory_status: MemoryStatus | None = None
    learning_report: LearningReport | None = None
    coach_report: CoachReport | None = None


@dataclass(frozen=True)
class AnalyticsResult:
    """Result of analytics computation."""

    analytics: DailyAnalytics | None
    summary_date: date
    request_id: int = 0


@dataclass(frozen=True)
class TimelineResult:
    """Result of timeline loading."""

    timeline: list[tuple[str, str, float, bool]]
    summary_date: date
    request_id: int = 0


@dataclass(frozen=True)
class CategoryTrendResult:
    """Result of category trend computation."""

    trend: list[tuple[date, float]]
    category: str


@dataclass(frozen=True)
class ProductivityTrendResult:
    """Result of productivity trend computation."""

    trend: list[tuple[date, float]]


@dataclass(frozen=True)
class RollingHistoryResult:
    """Result of rolling history computation."""

    history: RollingHistory
    end_date: date


class WorkerSignals(QObject):
    """Signals for worker completion."""

    snapshot_ready = Signal(object)  # SnapshotResult
    analytics_ready = Signal(object)  # AnalyticsResult
    timeline_ready = Signal(object)  # TimelineResult
    category_trend_ready = Signal(object)  # CategoryTrendResult
    productivity_trend_ready = Signal(object)  # ProductivityTrendResult
    rolling_history_ready = Signal(object)  # RollingHistoryResult
    error = Signal(str)


class SnapshotWorker(QRunnable):
    """Background worker for computing dashboard snapshot, timeline, and analytics."""

    def __init__(
        self,
        store: ActivityStore,
        analytics_engine: AnalyticsEngine,
        today: date,
        history_days: int,
        signals: WorkerSignals,
        *,
        dashboard_data: DashboardData | None = None,
        request_id: int = 0,
    ) -> None:
        super().__init__()
        self._store = store
        self._analytics_engine = analytics_engine
        self._dashboard_data = dashboard_data
        self._today = today
        self._history_days = history_days
        self._signals = signals
        self._request_id = request_id
        self.setAutoDelete(True)

    @Slot()
    def run(self) -> None:
        started_at = time.perf_counter()
        try:
            if self._dashboard_data is not None:
                snapshot = self._dashboard_data.snapshot(self._today, self._history_days)
            else:
                self._store.initialize()
                today_payload = self._store.get_summary(self._today)

                from paws_ai.dashboard.data import (
                    _snapshot_from_analytics,
                    _snapshot_from_payload,
                )

                today_snapshot: DaySnapshot | None
                if today_payload is not None:
                    today_snapshot = _snapshot_from_payload(
                        self._today,
                        today_payload,
                        self._analytics_engine,
                    )
                else:
                    live_analytics = self._analytics_engine.get_today_analytics(self._today)
                    today_snapshot = (
                        _snapshot_from_analytics(live_analytics)
                        if live_analytics is not None
                        else None
                    )

                recent: list[DaySnapshot] = []
                for summary_date in self._store.list_summary_dates(self._history_days):
                    payload = self._store.get_summary(summary_date)
                    if payload is not None:
                        recent.append(
                            _snapshot_from_payload(summary_date, payload, self._analytics_engine)
                        )

                snapshot = DashboardSnapshot(
                    today=today_snapshot,
                    recent_days=recent,
                    detail_observation_count=self._store.observation_count(),
                    database_path=self._store.path,
                )

            timeline: list[tuple[str, str, float, bool]] = []
            analytics: DailyAnalytics | None = None
            rich_timeline: list[TimelineEntry] = []
            app_breakdown: list[AppUsageSummary] = []
            seven_day_trend: list[SevenDayPoint] = []
            focus_session: FocusSessionState | None = None
            insights: list[DashboardInsight] = []
            monitored_dates: set[date] = set()
            memory_records: list[MemoryRecord] = []
            memory_status: MemoryStatus | None = None
            learning_report: LearningReport | None = None
            coach_report: CoachReport | None = None
            if self._dashboard_data is not None:
                seven_day_trend = self._dashboard_data.seven_day_trend(self._today)
                monitored_dates = self._dashboard_data.monitored_dates()
                monitored_dates.update(d.summary_date for d in snapshot.recent_days)
                if snapshot.today is not None:
                    monitored_dates.add(self._today)
                learning_report = self._dashboard_data.learning_report(self._today)
                mem_svc = self._dashboard_data.memory_service
                if mem_svc is not None:
                    memory_status = mem_svc.status()
                    memory_records = mem_svc.list_memories(limit=100)
            if snapshot.today is not None:
                day_obs = self._store.observations_for_date(self._today)
                if self._dashboard_data is not None:
                    timeline = self._dashboard_data.timeline(self._today)
                    rich_timeline = self._dashboard_data.rich_timeline(
                        self._today,
                        observations=day_obs,
                    )
                    app_breakdown = self._dashboard_data.app_breakdown(
                        self._today,
                        observations=day_obs,
                    )
                else:
                    timeline = [
                        (
                            obs.observed_at.astimezone().strftime("%H:%M"),
                            obs.activity_category,
                            obs.duration_seconds,
                            obs.is_idle,
                        )
                        for obs in day_obs
                    ]
                analytics = self._analytics_engine.get_analytics_for_date(self._today)
                if self._dashboard_data is not None:
                    focus_session = self._dashboard_data.focus_session(
                        self._today,
                        analytics,
                        observations=day_obs,
                    )
                    coach_report = self._dashboard_data.coach_report(
                        snapshot, analytics, seven_day_trend, learning=learning_report
                    )
                    insights = self._dashboard_data.build_insights(
                        snapshot, analytics, seven_day_trend, learning=learning_report
                    )

            duration_ms = (time.perf_counter() - started_at) * 1000.0
            logger.debug(
                "dashboard stage=refresh request_id=%d duration_ms=%.1f",
                self._request_id,
                duration_ms,
            )
            self._signals.snapshot_ready.emit(
                SnapshotResult(
                    snapshot=snapshot,
                    today=self._today,
                    timeline=timeline,
                    analytics=analytics,
                    request_id=self._request_id,
                    duration_ms=duration_ms,
                    rich_timeline=rich_timeline,
                    app_breakdown=app_breakdown,
                    seven_day_trend=seven_day_trend,
                    focus_session=focus_session,
                    insights=insights,
                    monitored_dates=monitored_dates,
                    memory_records=memory_records,
                    memory_status=memory_status,
                    learning_report=learning_report,
                    coach_report=coach_report,
                )
            )
        except Exception as e:
            self._signals.error.emit(f"Snapshot computation failed: {type(e).__name__}: {e}")


class AnalyticsWorker(QRunnable):
    """Background worker for computing daily analytics."""

    def __init__(
        self,
        analytics_engine: AnalyticsEngine,
        summary_date: date,
        signals: WorkerSignals,
        *,
        request_id: int = 0,
    ) -> None:
        super().__init__()
        self._analytics_engine = analytics_engine
        self._summary_date = summary_date
        self._signals = signals
        self._request_id = request_id
        self.setAutoDelete(True)

    @Slot()
    def run(self) -> None:
        try:
            analytics = self._analytics_engine.get_analytics_for_date(self._summary_date)
            self._signals.analytics_ready.emit(
                AnalyticsResult(analytics, self._summary_date, request_id=self._request_id)
            )
        except Exception as e:
            self._signals.error.emit(f"Analytics computation failed: {type(e).__name__}: {e}")


class TimelineWorker(QRunnable):
    """Background worker for loading timeline data."""

    def __init__(
        self,
        dashboard_data: DashboardData,
        summary_date: date,
        signals: WorkerSignals,
        *,
        request_id: int = 0,
    ) -> None:
        super().__init__()
        self._dashboard_data = dashboard_data
        self._summary_date = summary_date
        self._signals = signals
        self._request_id = request_id
        self.setAutoDelete(True)

    @Slot()
    def run(self) -> None:
        try:
            timeline = self._dashboard_data.timeline(self._summary_date)
            self._signals.timeline_ready.emit(
                TimelineResult(timeline, self._summary_date, request_id=self._request_id)
            )
        except Exception as e:
            self._signals.error.emit(f"Timeline loading failed: {type(e).__name__}: {e}")


class CategoryTrendWorker(QRunnable):
    """Background worker for computing category trend."""

    def __init__(
        self,
        dashboard_data: DashboardData,
        today: date,
        category: str,
        days: int,
        signals: WorkerSignals,
    ) -> None:
        super().__init__()
        self._dashboard_data = dashboard_data
        self._today = today
        self._category = category
        self._days = days
        self._signals = signals
        self.setAutoDelete(True)

    @Slot()
    def run(self) -> None:
        try:
            trend = self._dashboard_data.get_category_trend(self._today, self._category, self._days)
            self._signals.category_trend_ready.emit(CategoryTrendResult(trend, self._category))
        except Exception as e:
            self._signals.error.emit(f"Category trend computation failed: {type(e).__name__}: {e}")


class ProductivityTrendWorker(QRunnable):
    """Background worker for computing productivity trend."""

    def __init__(
        self,
        dashboard_data: DashboardData,
        today: date,
        days: int,
        signals: WorkerSignals,
    ) -> None:
        super().__init__()
        self._dashboard_data = dashboard_data
        self._today = today
        self._days = days
        self._signals = signals
        self.setAutoDelete(True)

    @Slot()
    def run(self) -> None:
        try:
            trend = self._dashboard_data.get_productivity_trend(self._today, self._days)
            self._signals.productivity_trend_ready.emit(ProductivityTrendResult(trend))
        except Exception as e:
            self._signals.error.emit(
                f"Productivity trend computation failed: {type(e).__name__}: {e}"
            )


class RollingHistoryWorker(QRunnable):
    """Background worker for computing rolling history."""

    def __init__(
        self,
        dashboard_data: DashboardData,
        end_date: date,
        days_back: int,
        signals: WorkerSignals,
    ) -> None:
        super().__init__()
        self._dashboard_data = dashboard_data
        self._end_date = end_date
        self._days_back = days_back
        self._signals = signals
        self.setAutoDelete(True)

    @Slot()
    def run(self) -> None:
        try:
            history = self._dashboard_data.get_rolling_history(self._end_date, self._days_back)
            self._signals.rolling_history_ready.emit(RollingHistoryResult(history, self._end_date))
        except Exception as e:
            self._signals.error.emit(f"Rolling history computation failed: {type(e).__name__}: {e}")


class DashboardWorkerManager(QObject):
    """Manages background workers for dashboard operations."""

    def __init__(
        self,
        dashboard_data: DashboardData,
        parent: QObject | None = None,
        *,
        throttle_ms: int = 500,
    ) -> None:
        super().__init__(parent)
        self._dashboard_data = dashboard_data
        self._thread_pool = QThreadPool.globalInstance()
        self._signals = WorkerSignals()
        self._refresh_in_progress = False
        self._shutting_down = False
        self._current_snapshot: DashboardSnapshot | None = None
        self._current_today: date | None = None
        self._latest_timeline: list[tuple[str, str, float, bool]] = []
        self._latest_analytics: DailyAnalytics | None = None
        self._latest_rich_timeline: list[TimelineEntry] = []
        self._latest_app_breakdown: list[AppUsageSummary] = []
        self._latest_seven_day_trend: list[SevenDayPoint] = []
        self._latest_focus_session: FocusSessionState | None = None
        self._latest_insights: list[DashboardInsight] = []
        self._latest_monitored_dates: set[date] = set()
        self._latest_memory_records: list[MemoryRecord] = []
        self._latest_memory_status: MemoryStatus | None = None
        self._latest_learning_report: LearningReport | None = None
        self._latest_coach_report: CoachReport | None = None
        self._last_refresh_duration_ms = 0.0
        self._last_refresh_started_at = 0.0
        self._throttle_ms = max(0, int(throttle_ms))
        self._pending_refresh: tuple[date, int] | None = None
        self._request_counter = 0
        self._latest_snapshot_request_id = 0
        self._latest_analytics_request_id = 0
        self._latest_timeline_request_id = 0

        self._throttle_timer = QTimer(self)
        self._throttle_timer.setSingleShot(True)
        self._throttle_timer.timeout.connect(self._flush_pending_refresh)

        # Connect signals to internal handlers
        self._signals.snapshot_ready.connect(self._on_snapshot_ready)
        self._signals.analytics_ready.connect(self._on_analytics_ready)
        self._signals.timeline_ready.connect(self._on_timeline_ready)
        self._signals.category_trend_ready.connect(self._on_category_trend_ready)
        self._signals.productivity_trend_ready.connect(self._on_productivity_trend_ready)
        self._signals.rolling_history_ready.connect(self._on_rolling_history_ready)
        self._signals.error.connect(self._on_error)

        # Callbacks for UI updates
        self.on_snapshot_ready: Callable[..., None] | None = None
        self.on_analytics_ready: Callable[[DailyAnalytics | None, date], None] | None = None
        self.on_timeline_ready: (
            Callable[[list[tuple[str, str, float, bool]], date], None] | None
        ) = None
        self.on_category_trend_ready: Callable[[list[tuple[date, float]], str], None] | None = None
        self.on_productivity_trend_ready: Callable[[list[tuple[date, float]]], None] | None = None
        self.on_rolling_history_ready: Callable[[RollingHistory, date], None] | None = None
        self.on_error: Callable[[str], None] | None = None

    @property
    def thread_pool(self) -> QThreadPool:
        return self._thread_pool

    @property
    def current_snapshot(self) -> DashboardSnapshot | None:
        return self._current_snapshot

    @property
    def current_today(self) -> date | None:
        return self._current_today

    @property
    def latest_timeline(self) -> list[tuple[str, str, float, bool]]:
        return self._latest_timeline

    @property
    def latest_analytics(self) -> DailyAnalytics | None:
        return self._latest_analytics

    @property
    def latest_rich_timeline(self) -> list[TimelineEntry]:
        return self._latest_rich_timeline

    @property
    def latest_app_breakdown(self) -> list[AppUsageSummary]:
        return self._latest_app_breakdown

    @property
    def latest_seven_day_trend(self) -> list[SevenDayPoint]:
        return self._latest_seven_day_trend

    @property
    def latest_focus_session(self) -> FocusSessionState | None:
        return self._latest_focus_session

    @property
    def latest_insights(self) -> list[DashboardInsight]:
        return self._latest_insights

    @property
    def latest_monitored_dates(self) -> set[date]:
        return self._latest_monitored_dates

    @property
    def latest_memory_records(self) -> list[MemoryRecord]:
        return self._latest_memory_records

    @property
    def latest_memory_status(self) -> MemoryStatus | None:
        return self._latest_memory_status

    @property
    def latest_learning_report(self) -> LearningReport | None:
        return self._latest_learning_report

    @property
    def latest_coach_report(self) -> CoachReport | None:
        return self._latest_coach_report

    @property
    def last_refresh_duration_ms(self) -> float:
        return self._last_refresh_duration_ms

    @property
    def is_refreshing(self) -> bool:
        return self._refresh_in_progress

    def refresh_snapshot(
        self,
        today: date,
        history_days: int = 14,
        *,
        force: bool = False,
    ) -> None:
        """Start throttled background snapshot/timeline/analytics computation."""
        if self._shutting_down:
            return
        if self._refresh_in_progress:
            # Coalesce bursts into one trailing refresh after the active job finishes.
            self._pending_refresh = (today, history_days)
            return
        elapsed_ms = (time.monotonic() - self._last_refresh_started_at) * 1000.0
        if (
            not force
            and self._last_refresh_started_at > 0.0
            and self._throttle_ms > 0
            and elapsed_ms < self._throttle_ms
        ):
            self._pending_refresh = (today, history_days)
            remaining_ms = max(1, int(self._throttle_ms - elapsed_ms))
            if not self._throttle_timer.isActive():
                self._throttle_timer.start(remaining_ms)
            return

        self._throttle_timer.stop()
        self._pending_refresh = None
        self._start_snapshot_worker(today, history_days)

    def _start_snapshot_worker(self, today: date, history_days: int) -> None:
        self._refresh_in_progress = True
        self._current_today = today
        self._last_refresh_started_at = time.monotonic()
        self._request_counter += 1
        request_id = self._request_counter
        self._latest_snapshot_request_id = request_id

        worker = SnapshotWorker(
            store=self._dashboard_data.store,
            analytics_engine=self._dashboard_data.analytics_engine,
            today=today,
            history_days=history_days,
            signals=self._signals,
            dashboard_data=self._dashboard_data,
            request_id=request_id,
        )
        self._thread_pool.start(worker)

    def _flush_pending_refresh(self) -> None:
        if self._shutting_down or self._refresh_in_progress:
            return
        pending = self._pending_refresh
        if pending is None:
            return
        self._pending_refresh = None
        self._start_snapshot_worker(pending[0], pending[1])

    def compute_analytics(self, summary_date: date) -> None:
        """Start background analytics computation."""
        if self._shutting_down:
            return
        self._request_counter += 1
        request_id = self._request_counter
        self._latest_analytics_request_id = request_id
        worker = AnalyticsWorker(
            analytics_engine=self._dashboard_data.analytics_engine,
            summary_date=summary_date,
            signals=self._signals,
            request_id=request_id,
        )
        self._thread_pool.start(worker)

    def load_timeline(self, summary_date: date) -> None:
        """Start background timeline loading."""
        if self._shutting_down:
            return
        self._request_counter += 1
        request_id = self._request_counter
        self._latest_timeline_request_id = request_id
        worker = TimelineWorker(
            dashboard_data=self._dashboard_data,
            summary_date=summary_date,
            signals=self._signals,
            request_id=request_id,
        )
        self._thread_pool.start(worker)

    def compute_category_trend(self, today: date, category: str, days: int = 14) -> None:
        """Start background category trend computation."""
        worker = CategoryTrendWorker(
            dashboard_data=self._dashboard_data,
            today=today,
            category=category,
            days=days,
            signals=self._signals,
        )
        self._thread_pool.start(worker)

    def compute_productivity_trend(self, today: date, days: int = 14) -> None:
        """Start background productivity trend computation."""
        worker = ProductivityTrendWorker(
            dashboard_data=self._dashboard_data,
            today=today,
            days=days,
            signals=self._signals,
        )
        self._thread_pool.start(worker)

    def compute_rolling_history(self, end_date: date, days_back: int = 40) -> None:
        """Start background rolling history computation."""
        worker = RollingHistoryWorker(
            dashboard_data=self._dashboard_data,
            end_date=end_date,
            days_back=days_back,
            signals=self._signals,
        )
        self._thread_pool.start(worker)

    def _on_snapshot_ready(self, result: SnapshotResult) -> None:
        if self._shutting_down:
            self._refresh_in_progress = False
            return
        if result.request_id and result.request_id < self._latest_snapshot_request_id:
            return
        self._current_snapshot = result.snapshot
        self._latest_timeline = result.timeline
        self._latest_analytics = result.analytics
        self._latest_rich_timeline = result.rich_timeline
        self._latest_app_breakdown = result.app_breakdown
        self._latest_seven_day_trend = result.seven_day_trend
        self._latest_focus_session = result.focus_session
        self._latest_insights = result.insights
        self._latest_monitored_dates = result.monitored_dates
        self._latest_memory_records = result.memory_records
        self._latest_memory_status = result.memory_status
        self._latest_learning_report = result.learning_report
        self._latest_coach_report = result.coach_report
        self._last_refresh_duration_ms = result.duration_ms
        self._refresh_in_progress = False
        if self.on_snapshot_ready:
            self.on_snapshot_ready(result.snapshot, result.today)
        if self._pending_refresh is not None and not self._throttle_timer.isActive():
            elapsed_ms = (time.monotonic() - self._last_refresh_started_at) * 1000.0
            delay_ms = max(0, int(self._throttle_ms - elapsed_ms))
            if delay_ms == 0:
                self._flush_pending_refresh()
            else:
                self._throttle_timer.start(delay_ms)

    def _on_analytics_ready(self, result: AnalyticsResult) -> None:
        if self._shutting_down:
            return
        if result.request_id and result.request_id < self._latest_analytics_request_id:
            return
        self._latest_analytics = result.analytics
        if self.on_analytics_ready:
            self.on_analytics_ready(result.analytics, result.summary_date)

    def _on_timeline_ready(self, result: TimelineResult) -> None:
        if self._shutting_down:
            return
        if result.request_id and result.request_id < self._latest_timeline_request_id:
            return
        self._latest_timeline = result.timeline
        if self.on_timeline_ready:
            self.on_timeline_ready(result.timeline, result.summary_date)

    def _on_category_trend_ready(self, result: CategoryTrendResult) -> None:
        if self.on_category_trend_ready:
            self.on_category_trend_ready(result.trend, result.category)

    def _on_productivity_trend_ready(self, result: ProductivityTrendResult) -> None:
        if self.on_productivity_trend_ready:
            self.on_productivity_trend_ready(result.trend)

    def _on_rolling_history_ready(self, result: RollingHistoryResult) -> None:
        if self.on_rolling_history_ready:
            self.on_rolling_history_ready(result.history, result.end_date)

    def _on_error(self, error: str) -> None:
        self._refresh_in_progress = False
        if self.on_error:
            self.on_error(error)
        if (
            not self._shutting_down
            and self._pending_refresh is not None
            and not self._throttle_timer.isActive()
        ):
            self._throttle_timer.start(max(1, self._throttle_ms))

    def resume(self) -> None:
        """Allow scheduling background work again after reopening a cached window."""
        self._shutting_down = False

    def shutdown(self) -> None:
        """Stop scheduling new work and wait for active workers to complete."""
        self._shutting_down = True
        self._pending_refresh = None
        self._throttle_timer.stop()
        self._thread_pool.waitForDone(5000)
