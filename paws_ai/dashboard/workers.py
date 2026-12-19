"""Background workers for dashboard operations to keep UI responsive."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

from paws_ai.analytics.engine import AnalyticsEngine, DailyAnalytics, RollingHistory
from paws_ai.dashboard.data import DashboardData, DashboardSnapshot, DaySnapshot
from paws_ai.monitoring.database import ActivityStore


@dataclass(frozen=True)
class SnapshotResult:
    """Result of a dashboard snapshot computation."""
    snapshot: DashboardSnapshot
    today: date


@dataclass(frozen=True)
class AnalyticsResult:
    """Result of analytics computation."""
    analytics: DailyAnalytics | None
    summary_date: date


@dataclass(frozen=True)
class TimelineResult:
    """Result of timeline loading."""
    timeline: list[tuple[str, str, float, bool]]
    summary_date: date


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
    """Background worker for computing dashboard snapshot."""

    def __init__(
        self,
        store: ActivityStore,
        analytics_engine: AnalyticsEngine,
        today: date,
        history_days: int,
        signals: WorkerSignals,
    ) -> None:
        super().__init__()
        self._store = store
        self._analytics_engine = analytics_engine
        self._today = today
        self._history_days = history_days
        self._signals = signals
        self.setAutoDelete(True)

    @Slot()
    def run(self) -> None:
        try:
            self._store.initialize()
            today_payload = self._store.get_summary(self._today)

            from paws_ai.dashboard.data import _snapshot_from_payload, _RECOMMENDATION_KEYS

            today_snapshot = (
                _snapshot_from_payload(self._today, today_payload, self._analytics_engine)
                if today_payload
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

            self._signals.snapshot_ready.emit(SnapshotResult(snapshot, self._today))
        except Exception as e:
            self._signals.error.emit(f"Snapshot computation failed: {type(e).__name__}: {e}")


class AnalyticsWorker(QRunnable):
    """Background worker for computing daily analytics."""

    def __init__(
        self,
        analytics_engine: AnalyticsEngine,
        summary_date: date,
        signals: WorkerSignals,
    ) -> None:
        super().__init__()
        self._analytics_engine = analytics_engine
        self._summary_date = summary_date
        self._signals = signals
        self.setAutoDelete(True)

    @Slot()
    def run(self) -> None:
        try:
            analytics = self._analytics_engine.get_analytics_for_date(self._summary_date)
            self._signals.analytics_ready.emit(AnalyticsResult(analytics, self._summary_date))
        except Exception as e:
            self._signals.error.emit(f"Analytics computation failed: {type(e).__name__}: {e}")


class TimelineWorker(QRunnable):
    """Background worker for loading timeline data."""

    def __init__(
        self,
        dashboard_data: DashboardData,
        summary_date: date,
        signals: WorkerSignals,
    ) -> None:
        super().__init__()
        self._dashboard_data = dashboard_data
        self._summary_date = summary_date
        self._signals = signals
        self.setAutoDelete(True)

    @Slot()
    def run(self) -> None:
        try:
            timeline = self._dashboard_data.timeline(self._summary_date)
            self._signals.timeline_ready.emit(TimelineResult(timeline, self._summary_date))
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
            self._signals.error.emit(f"Productivity trend computation failed: {type(e).__name__}: {e}")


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

    def __init__(self, dashboard_data: DashboardData, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._dashboard_data = dashboard_data
        self._thread_pool = QThreadPool.globalInstance()
        self._signals = WorkerSignals()
        self._refresh_in_progress = False
        self._current_snapshot: DashboardSnapshot | None = None
        self._current_today: date | None = None

        # Connect signals to internal handlers
        self._signals.snapshot_ready.connect(self._on_snapshot_ready)
        self._signals.analytics_ready.connect(self._on_analytics_ready)
        self._signals.timeline_ready.connect(self._on_timeline_ready)
        self._signals.category_trend_ready.connect(self._on_category_trend_ready)
        self._signals.productivity_trend_ready.connect(self._on_productivity_trend_ready)
        self._signals.rolling_history_ready.connect(self._on_rolling_history_ready)
        self._signals.error.connect(self._on_error)

        # Callbacks for UI updates
        self.on_snapshot_ready: Callable[[DashboardSnapshot, date], None] | None = None
        self.on_analytics_ready: Callable[[DailyAnalytics | None, date], None] | None = None
        self.on_timeline_ready: Callable[[list[tuple[str, str, float, bool]], date], None] | None = None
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
    def is_refreshing(self) -> bool:
        return self._refresh_in_progress

    def refresh_snapshot(self, today: date, history_days: int = 14) -> None:
        """Start background snapshot computation."""
        if self._refresh_in_progress:
            return
        self._refresh_in_progress = True
        self._current_today = today

        worker = SnapshotWorker(
            store=self._dashboard_data.store,
            analytics_engine=self._dashboard_data.analytics_engine,
            today=today,
            history_days=history_days,
            signals=self._signals,
        )
        self._thread_pool.start(worker)

    def compute_analytics(self, summary_date: date) -> None:
        """Start background analytics computation."""
        worker = AnalyticsWorker(
            analytics_engine=self._dashboard_data.analytics_engine,
            summary_date=summary_date,
            signals=self._signals,
        )
        self._thread_pool.start(worker)

    def load_timeline(self, summary_date: date) -> None:
        """Start background timeline loading."""
        worker = TimelineWorker(
            dashboard_data=self._dashboard_data,
            summary_date=summary_date,
            signals=self._signals,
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
        self._current_snapshot = result.snapshot
        self._refresh_in_progress = False
        if self.on_snapshot_ready:
            self.on_snapshot_ready(result.snapshot, result.today)

    def _on_analytics_ready(self, result: AnalyticsResult) -> None:
        if self.on_analytics_ready:
            self.on_analytics_ready(result.analytics, result.summary_date)

    def _on_timeline_ready(self, result: TimelineResult) -> None:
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

    def shutdown(self) -> None:
        """Wait for all workers to complete."""
        self._thread_pool.waitForDone(5000)