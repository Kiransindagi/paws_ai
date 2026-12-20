"""Minimalist editorial dashboard coordinator backed by async QThreadPool workers.

Every metric, chart, insight, and status comes from SQLite or live service
state. Monitoring stays off unless confirmed by the user, and destructive
deletes always require confirmation.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from typing import TYPE_CHECKING, Any, Protocol

from PySide6.QtCore import QTimer
from PySide6.QtGui import QCloseEvent, QIcon, QShowEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QMainWindow,
    QMessageBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from paws_ai.core.paths import branding_logo_path
from paws_ai.dashboard.components import (
    FloatingNavRail,
    TopHeaderBar,
    format_duration,
)
from paws_ai.dashboard.data import (
    AppUsageSummary,
    DashboardData,
    DashboardInsight,
    DashboardSnapshot,
    FocusSessionState,
    SevenDayPoint,
    TimelineEntry,
)
from paws_ai.dashboard.goals import DailyGoalStore
from paws_ai.dashboard.pages import (
    ActivityPage,
    InsightsPage,
    LearningPage,
    MemoryPage,
    OverviewPage,
    PetStudioPage,
    PrivacyPage,
)
from paws_ai.dashboard.themes import DARK_THEME, LIGHT_THEME, ThemePalette, build_stylesheet
from paws_ai.dashboard.workers import DashboardWorkerManager
from paws_ai.pet.preferences_store import PetPreferencesStore
from paws_ai.storage.retention_settings import RetentionSettings, RetentionSettingsStore

if TYPE_CHECKING:
    from paws_ai.intelligence.analytics.engine import DailyAnalytics
    from paws_ai.intelligence.coaching import CoachReport
    from paws_ai.intelligence.learning import LearningReport
    from paws_ai.intelligence.memory.models import MemoryRecord, MemoryStatus
    from paws_ai.intelligence.memory.service import SemanticMemoryService
    from paws_ai.intelligence.settings import LocalAISettings
    from paws_ai.intelligence.settings_store import LocalAISettingsStore
    from paws_ai.monitoring.privacy.settings import PrivacySettingsStore

ConfirmFn = Callable[[str, str], bool]


class _SignalLike(Protocol):
    def connect(self, slot: Callable[..., Any]) -> Any: ...


class _MonitoringLike(Protocol):
    @property
    def monitoring_changed(self) -> _SignalLike: ...

    @property
    def is_enabled(self) -> bool: ...

    def set_enabled(self, enabled: bool) -> None: ...


class _IntelligenceLike(Protocol):
    @property
    def runtime_status_changed(self) -> _SignalLike: ...

    def update_preferences(self, preferences: LocalAISettings) -> None: ...


class _PetLike(Protocol):
    def isVisible(self) -> bool: ...  # noqa: N802
    def setVisible(self, visible: bool) -> None: ...  # noqa: N802


class DashboardWindow(QMainWindow):
    """Main PAWS AI productivity dashboard window."""

    def __init__(
        self,
        data: DashboardData,
        *,
        today_provider: Callable[[], date] = date.today,
        monitoring: _MonitoringLike | None = None,
        intelligence: _IntelligenceLike | None = None,
        pet: _PetLike | None = None,
        memory_service: SemanticMemoryService | None = None,
        preferences_store: PetPreferencesStore | None = None,
        intelligence_store: LocalAISettingsStore | None = None,
        retention_store: RetentionSettingsStore | None = None,
        privacy_store: PrivacySettingsStore | None = None,
        goal_store: DailyGoalStore | None = None,
        open_ai_settings: Callable[[], None] | None = None,
        detail_retention_hours: float = 24.0,
        summary_retention_days: float = 40.0,
        excluded_processes: tuple[str, ...] = (),
        sensitive_title_terms: tuple[str, ...] = (),
        confirm: ConfirmFn | None = None,
        theme: str = "light",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("PAWS AI — Productivity Dashboard")
        logo_path = branding_logo_path()
        if logo_path.is_file():
            self.setWindowIcon(QIcon(str(logo_path)))
        self.resize(1380, 860)
        self.setMinimumSize(900, 600)

        self._data = data
        self._today_provider = today_provider
        self._selected_date: date = today_provider()
        self._monitoring = monitoring
        self._intelligence = intelligence
        self._pet = pet
        self._memory_service = memory_service or data.memory_service
        self._preferences_store = preferences_store
        self._intelligence_store = intelligence_store
        self._retention_store = retention_store
        self._privacy_store = privacy_store
        self._goal_store = goal_store or DailyGoalStore()
        self._open_ai_settings_cb = open_ai_settings
        self._detail_retention_hours = detail_retention_hours
        self._summary_retention_days = summary_retention_days
        self._excluded_processes = excluded_processes
        self._sensitive_title_terms = sensitive_title_terms
        self._confirm = confirm or self._default_confirm

        self._snapshot: DashboardSnapshot | None = None
        self._latest_analytics: DailyAnalytics | None = None
        self._latest_timeline: list[tuple[str, str, float, bool]] = []
        self._latest_rich_timeline: list[TimelineEntry] = []
        self._latest_apps: list[AppUsageSummary] = []
        self._latest_trend: list[SevenDayPoint] = []
        self._latest_focus: FocusSessionState | None = None
        self._latest_insights: list[DashboardInsight] = []
        self._latest_monitored_dates: set[date] = set()
        self._latest_memory_records: list[MemoryRecord] = []
        self._latest_memory_status: MemoryStatus | None = None
        self._latest_learning: LearningReport | None = None
        self._latest_coach: CoachReport | None = None
        self._monitoring_health: object | None = None
        self._inference_status: object | None = None
        self._runtime_status: object | None = None
        self._palette: ThemePalette = DARK_THEME if theme == "dark" else LIGHT_THEME
        self._pet_settings_loaded = False
        self._privacy_settings_loaded = False
        self._dirty_pages: set[int] = set()
        self._last_render_day: date = self._selected_date

        throttle_ms = 500 if os.environ.get("QT_QPA_PLATFORM") == "offscreen" else 1500
        self._worker_manager = DashboardWorkerManager(self._data, self, throttle_ms=throttle_ms)
        self._worker_manager.on_snapshot_ready = self._on_snapshot_ready
        self._worker_manager.on_analytics_ready = self._on_analytics_ready
        self._worker_manager.on_timeline_ready = self._on_timeline_ready
        self._worker_manager.on_error = self._on_worker_error

        self._live_refresh_timer = QTimer(self)
        self._live_refresh_timer.setInterval(10_000)
        self._live_refresh_timer.timeout.connect(self._on_live_refresh_tick)

        self._build_ui()
        self._expose_compat_refs()
        self.set_theme(self._palette.name)
        self._connect_services()

        if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            self._load_sync(self._selected_date)
        else:
            self.refresh()

    # ─── UI Construction ───

    def _build_ui(self) -> None:
        root = QWidget(self)
        root.setObjectName("root")
        self.setCentralWidget(root)

        outer = QHBoxLayout(root)
        outer.setContentsMargins(16, 16, 16, 16)
        outer.setSpacing(16)

        self._nav_rail = FloatingNavRail(root)
        self._nav_rail.toggle_pet_requested.connect(self._toggle_pet_visibility)
        outer.addWidget(self._nav_rail)

        main_col = QVBoxLayout()
        main_col.setSpacing(12)

        self._header = TopHeaderBar(root)
        self._header.toggle_monitoring_requested.connect(self._toggle_monitoring_from_header)
        self._header.toggle_theme_requested.connect(self.toggle_theme)
        self._header.open_settings_requested.connect(self._on_open_ai_settings)
        main_col.addWidget(self._header)

        self._stack = QStackedWidget(root)
        self._overview_page = OverviewPage(self._stack)
        self._activity_page = ActivityPage(self._stack)
        self._insights_page = InsightsPage(self._stack)
        self._memory_page = MemoryPage(self._stack)
        self._pet_page = PetStudioPage(self._stack)
        self._privacy_page = PrivacyPage(
            detail_retention_hours=self._detail_retention_hours,
            summary_retention_days=self._summary_retention_days,
            excluded_processes=self._excluded_processes,
            sensitive_title_terms=self._sensitive_title_terms,
            parent=self._stack,
        )
        self._learning_page = LearningPage(self._stack)

        for page in (
            self._overview_page,
            self._activity_page,
            self._insights_page,
            self._memory_page,
            self._pet_page,
            self._privacy_page,
            self._learning_page,
        ):
            self._stack.addWidget(page)
        main_col.addWidget(self._stack, 1)
        outer.addLayout(main_col, 1)

        # Navigation & page actions
        self._nav_rail.sidebar.currentRowChanged.connect(self._on_page_changed)
        self._overview_page.navigate_requested.connect(self._nav_rail.sidebar.setCurrentRow)
        self._overview_page.date_selected.connect(self._on_date_selected)
        self._overview_page.goals_card.goal_added.connect(self._on_goal_added)
        self._overview_page.goals_card.goal_toggled.connect(self._on_goal_toggled)
        self._overview_page.goals_card.goal_removed.connect(self._on_goal_removed)

        self._insights_page.open_settings_requested.connect(self._on_open_ai_settings)
        self._memory_page.delete_selected_requested.connect(self._delete_selected_day)
        self._memory_page.semantic_memory_toggled.connect(self._on_semantic_memory_toggled)
        self._memory_page.delete_memory_requested.connect(self._delete_selected_memory)
        self._memory_page.clear_memories_requested.connect(self._clear_all_memories)
        self._pet_page.save_requested.connect(self._save_pet_preferences)
        self._pet_page.toggle_visibility_requested.connect(self._toggle_pet_visibility)

        self._privacy_page.priv_monitoring.toggled.connect(self._on_monitoring_checkbox_toggled)
        self._privacy_page.save_ai_requested.connect(self._save_ai_settings)
        self._privacy_page.open_provider_dialog_requested.connect(self._on_open_ai_settings)
        self._privacy_page.save_retention_requested.connect(self._save_retention)
        self._privacy_page.save_privacy_requested.connect(self._save_privacy_settings)
        self._privacy_page.delete_all_requested.connect(self._delete_all_data)

    def _expose_compat_refs(self) -> None:
        """Preserve direct widget attributes relied upon by existing integration tests."""
        self._sidebar = self._nav_rail.sidebar
        self._sb_monitoring_pill = self._nav_rail.monitoring_pill
        self._ov_active = self._overview_page.ov_active
        self._ov_productive = self._overview_page.ov_productive
        self._ov_summary = self._overview_page.ov_summary
        self._ov_monitoring = self._overview_page.ov_monitoring
        self._act_timeline = self._activity_page.act_timeline
        self._act_category_chart = self._activity_page.act_category_chart
        self._act_daily_chart = self._activity_page.act_daily_chart
        self._act_productive = self._activity_page.act_productive
        self._ai_list = self._insights_page.ai_list
        self._ai_status_badge = self._insights_page.ai_status_badge
        self._ai_inference_status = self._insights_page.ai_inference_status
        self._mem_table = self._memory_page.mem_table
        self._mem_delete_button = self._memory_page.mem_delete_button
        self._mem_status = self._memory_page.mem_status
        self._pet_personality = self._pet_page.pet_personality
        self._pet_autonomous = self._pet_page.pet_autonomous
        self._pet_cursor = self._pet_page.pet_cursor
        self._pet_sleep = self._pet_page.pet_sleep
        self._pet_save_button = self._pet_page.pet_save_button
        self._pet_status = self._pet_page.pet_status
        self._priv_monitoring = self._privacy_page.priv_monitoring
        self._priv_monitoring_status = self._privacy_page.priv_monitoring_status
        self._priv_ai = self._privacy_page.priv_ai
        self._priv_ai_status = self._privacy_page.priv_ai_status
        self._ret_detail = self._privacy_page.ret_detail
        self._ret_summary = self._privacy_page.ret_summary
        self._ret_status = self._privacy_page.ret_status
        self._delete_button = self._privacy_page.delete_button
        self._priv_status = self._privacy_page.priv_status
        self._diag_accordion = self._privacy_page.diag_accordion
        self._diag_ocr_worker = self._privacy_page.diag_ocr_worker
        self._diag_queue = self._privacy_page.diag_queue
        self._diag_ocr_errors = self._privacy_page.diag_ocr_errors
        self._diag_ai_runtime = self._privacy_page.diag_ai_runtime

    def _connect_services(self) -> None:
        if self._intelligence is not None:
            self._intelligence.runtime_status_changed.connect(self._on_runtime_status)
            classification_completed = getattr(self._intelligence, "classification_completed", None)
            if classification_completed is not None and hasattr(
                classification_completed, "connect"
            ):
                classification_completed.connect(self._on_activity_updated)
            inference_status_changed = getattr(self._intelligence, "inference_status_changed", None)
            if inference_status_changed is not None and hasattr(
                inference_status_changed, "connect"
            ):
                inference_status_changed.connect(self._on_inference_status_changed)
            initial_inf = getattr(self._intelligence, "inference_status", None)
            if initial_inf is not None:
                self._inference_status = initial_inf
            initial_rt = getattr(self._intelligence, "runtime_status", None)
            if initial_rt is not None:
                self._runtime_status = initial_rt

        if self._monitoring is not None:
            self._monitoring.monitoring_changed.connect(self._on_monitoring_changed)
            status_changed = getattr(self._monitoring, "status_changed", None)
            if status_changed is not None and hasattr(status_changed, "connect"):
                status_changed.connect(self._on_monitoring_status_changed)
            observation_saved = getattr(self._monitoring, "observation_saved", None)
            if observation_saved is not None and hasattr(observation_saved, "connect"):
                observation_saved.connect(self._on_activity_updated)
            initial_health = getattr(self._monitoring, "health_snapshot", None)
            if callable(initial_health):
                self._monitoring_health = initial_health()

    # ─── Theme ───

    def set_theme(self, theme_name: str) -> None:
        self._palette = DARK_THEME if theme_name == "dark" else LIGHT_THEME
        self.setStyleSheet(build_stylesheet(self._palette))
        self._header.set_theme_icon(self._palette.name)
        self._overview_page.apply_theme(self._palette)
        self._activity_page.apply_theme(self._palette)
        self._insights_page.apply_theme(self._palette)
        self._learning_page.apply_theme(self._palette)

    def toggle_theme(self) -> None:
        self.set_theme("light" if self._palette.name == "dark" else "dark")

    # ─── Data Loading & Async Callbacks ───

    def refresh(self) -> None:
        self._worker_manager.refresh_snapshot(self._selected_date)

    def _load_sync(self, day: date) -> None:
        snapshot = self._data.snapshot(day)
        self._snapshot = snapshot
        trend = self._data.seven_day_trend(day)
        monitored = self._data.monitored_dates()
        monitored.update(item.summary_date for item in snapshot.recent_days)
        learning = self._data.learning_report(day)
        if snapshot.today is not None:
            monitored.add(day)
            timeline = self._data.timeline(day)
            rich_timeline = self._data.rich_timeline(day)
            apps = self._data.app_breakdown(day)
            analytics = self._data.get_analytics_for_date(day)
            focus = self._data.focus_session(day, analytics)
            coach = self._data.coach_report(snapshot, analytics, trend, learning=learning)
            insights = self._data.build_insights(snapshot, analytics, trend, learning=learning)
        else:
            timeline, rich_timeline, apps, analytics, focus, insights, coach = (
                [],
                [],
                [],
                None,
                None,
                [],
                None,
            )

        self._latest_timeline = timeline
        self._latest_rich_timeline = rich_timeline
        self._latest_apps = apps
        self._latest_trend = trend
        self._latest_focus = focus
        self._latest_insights = insights
        self._latest_analytics = analytics
        self._latest_monitored_dates = monitored
        self._latest_learning = learning
        self._latest_coach = coach
        if self._memory_service is not None:
            self._latest_memory_status = self._memory_service.status()
            self._latest_memory_records = self._memory_service.list_memories(limit=100)
        else:
            self._latest_memory_status = None
            self._latest_memory_records = []
        self._render_all(day)

    def _on_snapshot_ready(self, snapshot: DashboardSnapshot, day: date) -> None:
        self._snapshot = snapshot
        self._latest_timeline = self._worker_manager.latest_timeline
        self._latest_rich_timeline = self._worker_manager.latest_rich_timeline
        self._latest_apps = self._worker_manager.latest_app_breakdown
        self._latest_trend = self._worker_manager.latest_seven_day_trend
        self._latest_focus = self._worker_manager.latest_focus_session
        self._latest_insights = self._worker_manager.latest_insights
        self._latest_analytics = self._worker_manager.latest_analytics
        self._latest_monitored_dates = self._worker_manager.latest_monitored_dates
        self._latest_memory_status = self._worker_manager.latest_memory_status
        self._latest_memory_records = self._worker_manager.latest_memory_records
        self._latest_learning = self._worker_manager.latest_learning_report
        self._latest_coach = self._worker_manager.latest_coach_report
        self._render_all(day)

    def _on_analytics_ready(self, analytics: DailyAnalytics | None, _summary_date: date) -> None:
        self._latest_analytics = analytics
        self._render_all(self._selected_date)

    def _on_timeline_ready(
        self, timeline: list[tuple[str, str, float, bool]], _summary_date: date
    ) -> None:
        self._latest_timeline = timeline
        self._render_activity(self._selected_date)

    def _on_worker_error(self, message: str) -> None:
        self._priv_status.setText(message)

    def _on_live_refresh_tick(self) -> None:
        if (
            os.environ.get("QT_QPA_PLATFORM") == "offscreen"
            or not self.isVisible()
            or not self._is_monitoring_enabled()
        ):
            return
        self._worker_manager.refresh_snapshot(self._selected_date)

    def _on_activity_updated(self, *_args: object) -> None:
        self._worker_manager.refresh_snapshot(self._selected_date)

    def _on_date_selected(self, chosen: date) -> None:
        self._selected_date = chosen
        self._worker_manager.refresh_snapshot(chosen, force=True)

    # ─── Rendering ───

    def _is_monitoring_enabled(self) -> bool:
        return bool(self._monitoring is not None and getattr(self._monitoring, "is_enabled", False))

    def _on_page_changed(self, index: int) -> None:
        self._stack.setCurrentIndex(index)
        if index in self._dirty_pages:
            self._dirty_pages.discard(index)
            self._render_page_by_index(index, self._last_render_day)

    def _render_page_by_index(self, index: int, day: date) -> None:
        if index == 0:
            self._render_overview(day)
        elif index == 1:
            self._render_activity(day)
        elif index == 2:
            self._render_ai()
        elif index == 3:
            self._render_memory()
        elif index == 4:
            self._render_pet(force=not self._pet_settings_loaded)
        elif index == 5:
            self._render_privacy(force_form=not self._privacy_settings_loaded)
        elif index == 6:
            self._render_learning()

    def _render_overview(self, day: date) -> None:
        mon_on = self._is_monitoring_enabled()
        day_snap = self._snapshot.today if self._snapshot is not None else None
        goals = self._goal_store.load_goals(for_date=day)
        target_minutes = self._goal_store.focus_target_minutes()
        ai_banner = str(getattr(self._inference_status, "banner_message", "") or "")
        self._overview_page.update_view(
            today=day,
            day_snapshot=day_snap,
            monitoring_enabled=mon_on,
            apps=self._latest_apps,
            trend=self._latest_trend,
            focus=self._latest_focus,
            insights=self._latest_insights,
            monitored_dates=self._latest_monitored_dates,
            goals=goals,
            focus_target_minutes=target_minutes,
            learning=self._latest_learning,
            ai_banner_message=ai_banner,
        )

    def _update_header_ai_state(self) -> tuple[str, str]:
        rt = self._runtime_status
        inf = self._inference_status
        if rt is not None and getattr(rt, "available", False):
            badge = "Ready"
            dot = "#15803D"
        else:
            badge = "Unavailable"
            dot = "#D97706"

        if inf is not None:
            state = getattr(inf, "state", "unknown")
            reason = getattr(inf, "reason", "")
            inference_text = f"State: {state} — {reason}" if reason else f"State: {state}"
            if state == "disabled":
                self._header.set_ai_state("Rules Only", "#64748B")
            elif state == "cloud_blocked":
                self._header.set_ai_state("Cloud Blocked", "#D97706")
            elif state in ("ready", "active"):
                self._header.set_ai_state("AI Ready", "#15803D")
            else:
                self._header.set_ai_state(state.replace("_", " ").title(), "#D97706")
        else:
            inference_text = "Rules-only mode (no AI provider status reported)."
            self._header.set_ai_state(badge, dot)
        return badge, inference_text

    def _render_all(self, day: date) -> None:
        self._last_render_day = day
        mon_on = self._is_monitoring_enabled()
        day_snap = self._snapshot.today if self._snapshot is not None else None
        date_text = day.strftime("%A, %B %d, %Y")
        if day_snap is None or day_snap.active_seconds <= 0.0:
            summary_text = "No activity recorded yet for this date."
        else:
            summary_text = (
                f"{format_duration(day_snap.active_seconds)} active  •  "
                f"{format_duration(day_snap.productive_seconds)} productive"
            )
        self._header.set_context(date_text, summary_text)
        self._header.set_monitoring_state(mon_on)
        self._nav_rail.set_monitoring_active(mon_on)

        if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            self._dirty_pages.clear()
            self._render_overview(day)
            self._render_activity(day)
            self._render_ai()
            self._render_memory()
            self._render_pet(force=not self._pet_settings_loaded)
            self._render_privacy(force_form=not self._privacy_settings_loaded)
            self._render_learning()
            return

        self._update_header_ai_state()
        self._dirty_pages = {0, 1, 2, 3, 4, 5, 6}
        current = self._stack.currentIndex()
        self._dirty_pages.discard(current)
        self._render_page_by_index(current, day)

    def _render_learning(self) -> None:
        self._learning_page.update_view(
            learning=self._latest_learning,
            coach=self._latest_coach,
        )

    def _render_activity(self, _day: date) -> None:
        day_snap = self._snapshot.today if self._snapshot is not None else None
        daily_bars: list[tuple[str, float]] = []
        if self._snapshot is not None:
            for item in sorted(self._snapshot.recent_days, key=lambda d: d.summary_date):
                daily_bars.append((item.summary_date.strftime("%m-%d"), item.active_seconds))
            if day_snap is not None and not any(
                d.summary_date == day_snap.summary_date for d in self._snapshot.recent_days
            ):
                daily_bars.append(
                    (day_snap.summary_date.strftime("%m-%d"), day_snap.active_seconds)
                )
        switches = int(getattr(self._latest_analytics, "total_context_switches", 0) or 0)
        self._activity_page.update_view(
            day_snapshot=day_snap,
            daily_bars=daily_bars,
            timeline=self._latest_timeline,
            rich_timeline=self._latest_rich_timeline,
            apps=self._latest_apps,
            context_switches=switches,
        )

    def _render_ai(self) -> None:
        badge, inference_text = self._update_header_ai_state()
        inf = self._inference_status
        banner = str(getattr(inf, "banner_message", "") or "") if inf is not None else ""
        self._overview_page.set_ai_banner(banner)
        self._insights_page.update_provider_status(
            badge_text=badge,
            inference_text=inference_text,
            banner_message=banner,
        )
        day_snap = self._snapshot.today if self._snapshot is not None else None
        self._insights_page.update_view(
            day_snapshot=day_snap,
            insights=self._latest_insights,
            coach_report=self._latest_coach,
        )

    def _render_memory(self) -> None:
        recent = self._snapshot.recent_days if self._snapshot is not None else []
        detail_count = self._snapshot.detail_observation_count if self._snapshot is not None else 0
        self._memory_page.update_view(recent, detail_count=detail_count)
        self._memory_page.update_semantic_memory(
            self._latest_memory_status,
            self._latest_memory_records,
        )

    def _render_pet(self, *, force: bool = False) -> None:
        if (force or not self._pet_settings_loaded) and self._preferences_store is not None:
            self._pet_page.load_preferences(self._preferences_store.load())
            self._pet_settings_loaded = True

    def _render_privacy(self, *, force_form: bool = False) -> None:
        mon_on = self._is_monitoring_enabled()
        self._priv_monitoring.blockSignals(True)
        self._priv_monitoring.setChecked(mon_on)
        self._priv_monitoring.blockSignals(False)
        self._priv_monitoring_status.setText(
            "Monitoring enabled" if mon_on else "Monitoring disabled"
        )
        if force_form or not self._privacy_settings_loaded:
            if self._intelligence_store is not None:
                prefs = self._intelligence_store.load()
                self._priv_ai.setChecked(prefs.local_ai_enabled)
            if self._retention_store is not None:
                ret = self._retention_store.load()
                self._ret_detail.setValue(ret.detail_retention_hours)
                self._ret_summary.setValue(ret.summary_retention_days)
            if self._privacy_store is not None:
                priv = self._privacy_store.load()
                self._privacy_page.priv_browser_uia.setChecked(priv.browser_uia_enabled)
                self._privacy_page.excl_apps_input.setText(", ".join(priv.excluded_processes))
                self._privacy_page.excl_domains_input.setText(", ".join(priv.excluded_domains))
            self._privacy_settings_loaded = True
        self._render_browser_status()
        self._render_diagnostics()

    def _render_browser_status(self) -> None:
        if self._privacy_page.priv_browser_uia.isChecked():
            self._privacy_page.priv_browser_status.setText(
                "Built-in detection: Windows API + UI Automation + local OCR"
            )
        else:
            self._privacy_page.priv_browser_status.setText(
                "Built-in detection: Window title + local OCR (UI Automation off)"
            )

    def _render_diagnostics(self) -> None:
        health = self._monitoring_health
        if health is None:
            self._diag_ocr_worker.setText("OCR worker: stopped")
            self._diag_queue.setText("Queue depth: 0  •  dropped 0")
            self._diag_ocr_errors.setText("OCR errors: 0  •  crashes 0")
        else:
            pid = getattr(health, "ocr_worker_pid", None)
            state = getattr(health, "ocr_worker_state", "stopped")
            pid_text = f"PID {pid}" if pid is not None else "no PID"
            last_ms = float(getattr(health, "last_ocr_ms", 0.0) or 0.0)
            self._diag_ocr_worker.setText(
                f"OCR worker: {state} ({pid_text})  •  last {last_ms:.0f} ms"
            )
            depth = int(getattr(health, "ocr_queue_depth", 0) or 0)
            dropped = int(getattr(health, "ocr_dropped_frames", 0) or 0)
            self._diag_queue.setText(f"Queue depth: {depth}  •  dropped {dropped}")
            errors = int(getattr(health, "ocr_error_count", 0) or 0)
            crashes = int(getattr(health, "ocr_crash_count", 0) or 0)
            self._diag_ocr_errors.setText(f"OCR errors: {errors}  •  crashes {crashes}")

        rt = self._runtime_status
        if rt is None or not getattr(rt, "available", False):
            self._diag_ai_runtime.setText("AI runtime: unavailable")
        else:
            self._diag_ai_runtime.setText(f"AI runtime: available ({getattr(rt, 'version', '')})")

    # ─── Service Slots ───

    def _on_monitoring_changed(self, enabled: bool) -> None:
        self._header.set_monitoring_state(enabled)
        self._nav_rail.set_monitoring_active(enabled)
        self._ov_monitoring.set_value(
            "Active" if enabled else "Off",
            "Local capture on" if enabled else "Opt-in required",
        )
        self._priv_monitoring.blockSignals(True)
        self._priv_monitoring.setChecked(enabled)
        self._priv_monitoring.blockSignals(False)
        self._priv_monitoring_status.setText(
            "Monitoring enabled" if enabled else "Monitoring disabled"
        )
        if enabled and os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            self._live_refresh_timer.start()
        else:
            self._live_refresh_timer.stop()
        self._render_browser_status()
        self._worker_manager.refresh_snapshot(self._selected_date, force=True)

    def _on_monitoring_status_changed(self, health: object) -> None:
        self._monitoring_health = health
        self._render_diagnostics()

    def _on_runtime_status(self, status: object) -> None:
        self._runtime_status = status
        self._render_ai()
        self._render_diagnostics()

    def _on_inference_status_changed(self, status: object) -> None:
        self._inference_status = status
        self._render_ai()

    # ─── User Actions ───

    def _toggle_monitoring_from_header(self) -> None:
        target = not self._is_monitoring_enabled()
        self._set_monitoring_with_consent(target)

    def _on_monitoring_checkbox_toggled(self, checked: bool) -> None:
        self._set_monitoring_with_consent(checked)

    def _set_monitoring_with_consent(self, enabled: bool) -> None:
        if self._monitoring is None:
            self._priv_monitoring.blockSignals(True)
            self._priv_monitoring.setChecked(False)
            self._priv_monitoring.blockSignals(False)
            return
        if enabled:
            accepted = self._confirm(
                "Enable Local Monitoring?",
                "PAWS AI will capture active window titles and run local OCR on this "
                "device only. Screenshots are never saved to disk or sent externally.",
            )
            if not accepted:
                self._priv_monitoring.blockSignals(True)
                self._priv_monitoring.setChecked(False)
                self._priv_monitoring.blockSignals(False)
                return
        self._monitoring.set_enabled(enabled)
        self._header.set_monitoring_state(enabled)
        self._nav_rail.set_monitoring_active(enabled)
        self._ov_monitoring.set_value("Active" if enabled else "Off")
        self._priv_monitoring_status.setText(
            "Monitoring enabled" if enabled else "Monitoring disabled"
        )

    def _on_goal_added(self, title: str, target_minutes: int) -> None:
        try:
            self._goal_store.add_goal(title, target_minutes, for_date=self._selected_date)
        except (OSError, ValueError):
            return
        self._overview_page.goals_card.set_goals(
            self._goal_store.load_goals(for_date=self._selected_date)
        )

    def _on_goal_toggled(self, goal_id: str) -> None:
        try:
            self._goal_store.toggle_goal(goal_id)
        except OSError:
            return
        self._overview_page.goals_card.set_goals(
            self._goal_store.load_goals(for_date=self._selected_date)
        )

    def _on_goal_removed(self, goal_id: str) -> None:
        try:
            self._goal_store.remove_goal(goal_id)
        except OSError:
            return
        self._overview_page.goals_card.set_goals(
            self._goal_store.load_goals(for_date=self._selected_date)
        )

    def _on_open_ai_settings(self) -> None:
        if self._open_ai_settings_cb is not None:
            self._open_ai_settings_cb()
        else:
            self._nav_rail.sidebar.setCurrentRow(5)

    def _toggle_pet_visibility(self) -> None:
        if self._pet is None:
            return
        toggle_fn = getattr(self._pet, "toggle_visibility", None)
        if callable(toggle_fn):
            toggle_fn()
        else:
            self._pet.setVisible(not self._pet.isVisible())

    def _save_pet_preferences(self) -> None:
        if self._preferences_store is None:
            self._pet_status.setText("Pet preferences store unavailable in this session.")
            return
        updated = self._pet_page.current_preferences()
        try:
            self._preferences_store.save(updated)
        except OSError:
            self._pet_status.setText("Could not save pet preferences.")
            return
        apply_prefs = (
            getattr(self._pet, "apply_preferences", None) if self._pet is not None else None
        )
        if callable(apply_prefs):
            apply_prefs(updated)
        self._pet_status.setText("Pet preferences saved.")

    def _save_ai_settings(self) -> None:
        if self._intelligence_store is None or self._intelligence is None:
            self._priv_ai_status.setText("AI settings not available in this session.")
            return
        current = self._intelligence_store.load()
        updated = replace(current, local_ai_enabled=self._priv_ai.isChecked())
        try:
            self._intelligence_store.save(updated)
        except OSError:
            self._priv_ai_status.setText("AI settings could not be saved.")
            return
        self._intelligence.update_preferences(updated)
        self._priv_ai_status.setText("AI settings saved.")

    def _save_retention(self) -> None:
        if self._retention_store is None:
            self._ret_status.setText("Retention settings not available in this session.")
            return
        try:
            updated = RetentionSettings(
                detail_retention_hours=self._ret_detail.value(),
                summary_retention_days=self._ret_summary.value(),
            )
        except ValueError as error:
            self._ret_status.setText(str(error))
            return
        try:
            self._retention_store.save(updated)
        except OSError:
            self._ret_status.setText("Retention settings could not be saved.")
            return
        self._ret_status.setText("Retention settings saved.")

    def _save_privacy_settings(self) -> None:
        if self._privacy_store is None:
            self._privacy_page.excl_status.setText(
                "Privacy settings store unavailable in this session."
            )
            return
        from paws_ai.monitoring.privacy.settings import PrivacySettings

        apps = tuple(
            p.strip() for p in self._privacy_page.excl_apps_input.text().split(",") if p.strip()
        )
        domains = tuple(
            d.strip().casefold().removeprefix("www.")
            for d in self._privacy_page.excl_domains_input.text().split(",")
            if d.strip()
        )
        current = self._privacy_store.load()
        updated = replace(
            current,
            browser_uia_enabled=self._privacy_page.priv_browser_uia.isChecked(),
            excluded_processes=apps,
            excluded_domains=domains,
        )
        if not isinstance(updated, PrivacySettings):
            return
        try:
            self._privacy_store.save(updated)
        except OSError:
            self._privacy_page.excl_status.setText("Could not save privacy controls.")
            return
        updater = getattr(self._monitoring, "update_privacy_settings", None)
        if callable(updater):
            updater(updated)
        self._render_browser_status()
        self._privacy_page.excl_status.setText("Privacy controls saved.")

    def _delete_selected_day(self) -> None:
        chosen = self._memory_page.selected_date()
        if chosen is None:
            self._mem_status.setText("Select a day first before deleting.")
            return
        if not self._confirm(
            "Delete Selected Day?",
            f"Permanently remove all stored data for {chosen.isoformat()}?",
        ):
            self._mem_status.setText("Deletion cancelled. No data was removed.")
            return
        self._data.delete_day(chosen)
        self._mem_status.setText(f"Deleted data for {chosen.isoformat()}.")
        self._refresh_after_mutation()

    def _on_semantic_memory_toggled(self, enabled: bool) -> None:
        if self._intelligence_store is None:
            self._memory_page.sem_action_status.setText(
                "Semantic memory settings store unavailable in this session."
            )
            return
        current = self._intelligence_store.load()
        updated = replace(current, semantic_memory_enabled=bool(enabled))
        try:
            self._intelligence_store.save(updated)
        except OSError:
            self._memory_page.sem_action_status.setText("Could not save semantic memory setting.")
            return
        if self._intelligence is not None:
            self._intelligence.update_preferences(updated)
        self._memory_page.sem_action_status.setText(
            "Semantic memory enabled." if enabled else "Semantic memory disabled."
        )
        self._worker_manager.refresh_snapshot(self._selected_date, force=True)

    def _delete_selected_memory(self, memory_id: str) -> None:
        if self._memory_service is None:
            return
        if not self._confirm(
            "Delete Selected Memory?",
            "Permanently remove this derived semantic memory and its embedding?",
        ):
            self._memory_page.sem_action_status.setText("Deletion cancelled.")
            return
        deleted = self._memory_service.delete_memory(memory_id)
        self._memory_page.sem_action_status.setText(
            "Deleted selected semantic memory." if deleted else "Memory record not found."
        )
        self._refresh_after_mutation()

    def _clear_all_memories(self) -> None:
        if self._memory_service is None:
            return
        if not self._confirm(
            "Clear All Semantic Memories?",
            "Permanently remove every stored derived memory and embedding vector?",
        ):
            self._memory_page.sem_action_status.setText("Clear cancelled.")
            return
        removed = self._memory_service.clear_all_memories()
        self._memory_page.sem_action_status.setText(f"Cleared {removed} semantic memory record(s).")
        self._refresh_after_mutation()

    def _delete_all_data(self) -> None:
        if not self._confirm(
            "Delete All Local Data?",
            "This permanently removes every observation and summary stored locally.",
        ):
            self._priv_status.setText("Deletion cancelled. No data was removed.")
            return
        counts = self._data.delete_all_local_data()
        total = sum(counts.values()) if isinstance(counts, dict) else 0
        self._priv_status.setText(f"Deleted {total} local record(s).")
        self._refresh_after_mutation()

    def _refresh_after_mutation(self) -> None:
        if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            self._load_sync(self._selected_date)
        else:
            self._worker_manager.refresh_snapshot(self._selected_date, force=True)

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        self._worker_manager.resume()
        if self._is_monitoring_enabled() and os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            self._live_refresh_timer.start()
        super().showEvent(event)

    def _default_confirm(self, title: str, text: str) -> bool:
        result = QMessageBox.question(
            self,
            title,
            text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return result == QMessageBox.StandardButton.Yes

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        self._live_refresh_timer.stop()
        self._worker_manager.shutdown()
        super().closeEvent(event)


__all__ = ["DashboardWindow", "format_duration"]
