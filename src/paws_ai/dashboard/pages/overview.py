"""Overview page: asymmetric 3-column bento dashboard inspired by the reference."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from paws_ai.core.taxonomy import category_label, classify_productivity
from paws_ai.dashboard.components import (
    BasisTag,
    CategoryBarChart,
    DailyGoalsCard,
    DarkFocusCard,
    HeroOverviewCard,
    MetricTile,
    MiniMonthCalendarCard,
    PillBarTrendChart,
    SurfaceCard,
    format_duration,
)
from paws_ai.dashboard.data import (
    AppUsageSummary,
    DashboardInsight,
    DaySnapshot,
    FocusSessionState,
    SevenDayPoint,
)
from paws_ai.dashboard.goals import DailyGoal
from paws_ai.dashboard.themes import LIGHT_THEME, ThemePalette
from paws_ai.intelligence.learning import LearningReport
from paws_ai.monitoring.browser.models import site_display_name


def _cat_sum(categories: dict[str, float], *keys: str) -> float:
    targets = set(keys)
    return sum(max(0.0, float(v)) for k, v in categories.items() if k in targets)


class OverviewPage(QScrollArea):
    """Primary dashboard page answering today's key productivity questions at a glance."""

    navigate_requested = Signal(int)
    date_selected = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self._palette: ThemePalette = LIGHT_THEME
        self._is_compact: bool | None = None

        content = QWidget(self)
        self._root_layout = QVBoxLayout(content)
        self._root_layout.setContentsMargins(0, 2, 2, 8)
        self._root_layout.setSpacing(12)

        self.ai_status_banner = QLabel("", content)
        self.ai_status_banner.setObjectName("aiStatusBanner")
        self.ai_status_banner.setWordWrap(True)
        self.ai_status_banner.hide()
        self._root_layout.addWidget(self.ai_status_banner)

        self._top_row = QHBoxLayout()
        self._top_row.setContentsMargins(0, 0, 0, 0)
        self._top_row.setSpacing(12)
        self._root_layout.addLayout(self._top_row, 1)

        # ── Column 1 (Hero + Metric Tiles + Top Apps & Categories) ──
        self._col1_widget = QWidget(content)
        col1 = QVBoxLayout(self._col1_widget)
        col1.setContentsMargins(0, 0, 0, 0)
        col1.setSpacing(12)

        self.hero_card = HeroOverviewCard(self._col1_widget)
        self.hero_card.view_activity_requested.connect(lambda: self.navigate_requested.emit(1))
        col1.addWidget(self.hero_card)

        metric_row = QHBoxLayout()
        metric_row.setSpacing(8)
        self.ov_active = MetricTile("Active", "No data yet", parent=self._col1_widget)
        self.ov_productive = MetricTile("Productive", "No data yet", parent=self._col1_widget)
        self.ov_summary = MetricTile("Summary", "None yet", parent=self._col1_widget)
        self.ov_monitoring = MetricTile("Monitoring", "Off", parent=self._col1_widget)
        metric_row.addWidget(self.ov_active, 1)
        metric_row.addWidget(self.ov_productive, 1)
        metric_row.addWidget(self.ov_summary, 1)
        metric_row.addWidget(self.ov_monitoring, 1)
        col1.addLayout(metric_row)

        view_learning_btn = QPushButton("View Learning", self._col1_widget)
        view_learning_btn.setObjectName("linkButton")
        view_learning_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        view_learning_btn.clicked.connect(lambda: self.navigate_requested.emit(6))
        self._breakdown_card = SurfaceCard(self._col1_widget, padding=12)
        self._breakdown_card.add_header(
            "Today's Focus Breakdown",
            "Measured durations by activity type",
            right_widget=view_learning_btn,
        )
        bd_row = QHBoxLayout()
        bd_row.setSpacing(8)
        self.ov_breakdown_labels: dict[str, QLabel] = {}
        for key, label in (
            ("learning", "Learning"),
            ("research", "Research"),
            ("coding", "Coding"),
            ("entertainment", "Entertainment"),
            ("unknown", "Unknown"),
            ("switches", "Switches"),
        ):
            chip = QFrame(self._breakdown_card)
            chip.setObjectName("mutedCard")
            chip_col = QVBoxLayout(chip)
            chip_col.setContentsMargins(8, 6, 8, 6)
            chip_col.setSpacing(1)
            k_lbl = QLabel(label, chip)
            k_lbl.setObjectName("mutedText")
            v_lbl = QLabel("—", chip)
            v_lbl.setObjectName("cardTitle")
            chip_col.addWidget(k_lbl)
            chip_col.addWidget(v_lbl)
            bd_row.addWidget(chip, 1)
            self.ov_breakdown_labels[key] = v_lbl
        self._breakdown_card.body_layout.addLayout(bd_row)
        col1.addWidget(self._breakdown_card)

        lower_row = QHBoxLayout()
        lower_row.setSpacing(12)

        see_apps_btn = QPushButton("See All", self._col1_widget)
        see_apps_btn.setObjectName("linkButton")
        see_apps_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        see_apps_btn.clicked.connect(lambda: self.navigate_requested.emit(1))
        self._apps_card = SurfaceCard(self._col1_widget, padding=14)
        self._apps_card.add_header(
            "Top Apps",
            "Observed usage",
            right_widget=see_apps_btn,
        )
        self._apps_host = QWidget(self._apps_card)
        self._apps_layout = QVBoxLayout(self._apps_host)
        self._apps_layout.setContentsMargins(0, 0, 0, 0)
        self._apps_layout.setSpacing(6)
        self._apps_card.body_layout.addWidget(self._apps_host)
        self._apps_card.body_layout.addStretch(1)

        self._cats_card = SurfaceCard(self._col1_widget, padding=14)
        self._cats_card.add_header("Categories", "By activity")
        self.category_chart = CategoryBarChart(self._cats_card, compact=True)
        self.category_chart.setMinimumHeight(140)
        self._cats_card.body_layout.addWidget(self.category_chart, 1)

        lower_row.addWidget(self._apps_card, 1)
        lower_row.addWidget(self._cats_card, 1)
        col1.addLayout(lower_row, 1)

        # ── Column 2 (7-Day Trend + Dark Focus Card + Key Insights) ──
        self._col2_widget = QWidget(content)
        col2 = QVBoxLayout(self._col2_widget)
        col2.setContentsMargins(0, 0, 0, 0)
        col2.setSpacing(12)

        self._trend_card = SurfaceCard(self._col2_widget, padding=14)
        self._trend_total = QLabel("—", self._trend_card)
        self._trend_total.setObjectName("trendTotal")
        self._trend_card.add_header(
            "Productivity Trend",
            "Last 7 days",
            right_widget=self._trend_total,
        )
        self.trend_chart = PillBarTrendChart(self._trend_card)
        self.trend_chart.setMinimumHeight(160)
        self._trend_card.body_layout.addWidget(self.trend_chart)
        self._trend_note = QLabel(
            "Dashed bars mark days with no data.",
            self._trend_card,
        )
        self._trend_note.setObjectName("mutedText")
        self._trend_card.body_layout.addWidget(self._trend_note)
        col2.addWidget(self._trend_card)

        self.focus_card = DarkFocusCard(self._col2_widget)
        col2.addWidget(self.focus_card)

        see_insights_btn = QPushButton("See All", self._col2_widget)
        see_insights_btn.setObjectName("linkButton")
        see_insights_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        see_insights_btn.clicked.connect(lambda: self.navigate_requested.emit(2))
        self._insights_card = SurfaceCard(self._col2_widget, padding=14)
        self._insights_card.add_header(
            "Key Insights",
            "Measured & AI",
            right_widget=see_insights_btn,
        )
        self._insights_host = QWidget(self._insights_card)
        self._insights_layout = QVBoxLayout(self._insights_host)
        self._insights_layout.setContentsMargins(0, 0, 0, 0)
        self._insights_layout.setSpacing(8)
        self._insights_card.body_layout.addWidget(self._insights_host)
        self._insights_card.body_layout.addStretch(1)
        col2.addWidget(self._insights_card, 1)

        # ── Column 3 (Calendar + Daily Goals) — reflows below on compact widths ──
        self._col3_widget = QWidget(content)
        self._col3_layout = QVBoxLayout(self._col3_widget)
        self._col3_layout.setContentsMargins(0, 0, 0, 0)
        self._col3_layout.setSpacing(12)

        self._bottom_row_widget = QWidget(content)
        self._bottom_row_layout = QHBoxLayout(self._bottom_row_widget)
        self._bottom_row_layout.setContentsMargins(0, 0, 0, 0)
        self._bottom_row_layout.setSpacing(12)

        self.calendar_card = MiniMonthCalendarCard(content)
        self.calendar_card.date_selected.connect(self.date_selected.emit)
        self.goals_card = DailyGoalsCard(content)

        self._top_row.addWidget(self._col1_widget, 44)
        self._top_row.addWidget(self._col2_widget, 31)
        self._top_row.addWidget(self._col3_widget, 25)
        self._root_layout.addWidget(self._bottom_row_widget)

        self.setWidget(content)
        self._apply_responsive_layout(1200)

    @property
    def is_compact_layout(self) -> bool:
        return bool(self._is_compact)

    def _apply_responsive_layout(self, viewport_width: int) -> None:
        compact = viewport_width < 960
        if compact == self._is_compact:
            return
        self._is_compact = compact

        self._col3_layout.removeWidget(self.calendar_card)
        self._col3_layout.removeWidget(self.goals_card)
        self._bottom_row_layout.removeWidget(self.calendar_card)
        self._bottom_row_layout.removeWidget(self.goals_card)

        if compact:
            self._col3_widget.hide()
            self._top_row.setStretch(0, 56)
            self._top_row.setStretch(1, 44)
            self._top_row.setStretch(2, 0)
            self._bottom_row_layout.addWidget(self.calendar_card, 48)
            self._bottom_row_layout.addWidget(self.goals_card, 52)
            self._bottom_row_widget.show()
        else:
            self._bottom_row_widget.hide()
            self._col3_layout.addWidget(self.calendar_card)
            self._col3_layout.addWidget(self.goals_card, 1)
            self._col3_widget.show()
            self._top_row.setStretch(0, 44)
            self._top_row.setStretch(1, 31)
            self._top_row.setStretch(2, 25)

        self.calendar_card.show()
        self.goals_card.show()

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        viewport = self.viewport()
        if viewport is not None and viewport.width() > 0:
            self._apply_responsive_layout(viewport.width())

    def set_ai_banner(self, message: str) -> None:
        cleaned = message.strip()
        if not cleaned:
            self.ai_status_banner.clear()
            self.ai_status_banner.hide()
            return
        self.ai_status_banner.setText(cleaned)
        is_restored = "restored" in cleaned.lower()
        bg = "#14532D" if (self._palette.name == "dark" and is_restored) else "#DCFCE7"
        fg = "#DCFCE7" if (self._palette.name == "dark" and is_restored) else "#166534"
        border = "#22C55E" if is_restored else "#D97706"
        if not is_restored:
            bg = "#451A03" if self._palette.name == "dark" else "#FEF3C7"
            fg = "#FEF3C7" if self._palette.name == "dark" else "#92400E"
        self.ai_status_banner.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border: 1px solid {border}; "
            "border-radius: 10px; padding: 8px 12px; font-size: 12px; font-weight: 600;"
        )
        self.ai_status_banner.show()

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.category_chart.apply_theme(palette)
        self.trend_chart.apply_theme(palette)
        self.focus_card.apply_theme(palette)
        self.calendar_card.apply_theme(palette)
        self.goals_card.apply_theme(palette)
        if self.ai_status_banner.text().strip():
            self.set_ai_banner(self.ai_status_banner.text())

    def update_view(
        self,
        *,
        today: date,
        day_snapshot: DaySnapshot | None,
        monitoring_enabled: bool,
        apps: list[AppUsageSummary],
        trend: list[SevenDayPoint],
        focus: FocusSessionState | None,
        insights: list[DashboardInsight],
        monitored_dates: set[date],
        goals: list[DailyGoal],
        focus_target_minutes: int,
        learning: LearningReport | None = None,
        ai_banner_message: str = "",
    ) -> None:
        self.set_ai_banner(ai_banner_message)
        self.hero_card.set_snapshot(day_snapshot, focus_target_minutes=focus_target_minutes)

        if day_snapshot is None or (
            day_snapshot.active_seconds <= 0.0 and day_snapshot.idle_seconds <= 0.0
        ):
            self.ov_active.set_value("No data yet", "No observations")
            self.ov_productive.set_value("No data yet", "No observations")
            self.ov_summary.set_value("None yet", "Waiting for day")
            for v_lbl in self.ov_breakdown_labels.values():
                v_lbl.setText("—")
        else:
            self.ov_active.set_value(
                format_duration(day_snapshot.active_seconds),
                f"{format_duration(day_snapshot.idle_seconds)} idle",
            )
            self.ov_productive.set_value(
                format_duration(day_snapshot.productive_seconds),
                "Live today" if day_snapshot.source == "live" else "Saved summary",
            )
            summary_val = (
                "Live"
                if day_snapshot.source == "live"
                else day_snapshot.ai_status.replace("_", " ").title()
            )
            self.ov_summary.set_value(summary_val, day_snapshot.model_name or "")
            cats = day_snapshot.category_seconds
            learning_secs = (
                learning.total_learning_seconds
                if learning is not None and learning.has_data
                else _cat_sum(cats, "learning")
            )
            research_secs = _cat_sum(cats, "research")
            coding_secs = _cat_sum(cats, "coding", "debugging")
            ent_secs = _cat_sum(cats, "entertainment", "social_media")
            unk_secs = _cat_sum(cats, "unknown", "other")
            self.ov_breakdown_labels["learning"].setText(format_duration(learning_secs))
            self.ov_breakdown_labels["research"].setText(format_duration(research_secs))
            self.ov_breakdown_labels["coding"].setText(format_duration(coding_secs))
            self.ov_breakdown_labels["entertainment"].setText(format_duration(ent_secs))
            self.ov_breakdown_labels["unknown"].setText(format_duration(unk_secs))
            self.ov_breakdown_labels["switches"].setText(str(day_snapshot.context_switch_count))
        self.ov_monitoring.set_value(
            "Active" if monitoring_enabled else "Off",
            "Local capture on" if monitoring_enabled else "Opt-in required",
        )

        self.category_chart.set_data(day_snapshot.category_seconds if day_snapshot else {})
        self.trend_chart.set_points(trend)
        total_week = sum(pt.total_seconds for pt in trend if pt.has_data)
        self._trend_total.setText(format_duration(total_week) if total_week > 0 else "—")
        self.focus_card.set_state(focus)
        self.calendar_card.set_state(today, monitored_dates)
        self.goals_card.set_goals(goals)
        self._render_apps(apps)
        self._render_insights(insights)

    def _clear_layout(self, layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            if item is None:
                continue
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

    def _render_apps(self, apps: list[AppUsageSummary]) -> None:
        self._clear_layout(self._apps_layout)
        if not apps:
            empty = QLabel("No application usage recorded for this day.", self._apps_host)
            empty.setWordWrap(True)
            empty.setStyleSheet(
                f"color: {self._palette.text_muted}; font-size: 11px; background: transparent;"
            )
            self._apps_layout.addWidget(empty)
            return

        for app in apps[:4]:
            row_widget = QWidget(self._apps_host)
            row = QHBoxLayout(row_widget)
            row.setContentsMargins(0, 2, 0, 2)
            row.setSpacing(8)
            name_col = QVBoxLayout()
            name_col.setSpacing(1)
            display_title = app.application
            if app.top_domains:
                sites = ", ".join(site_display_name(d) for d in app.top_domains[:2])
                display_title = f"{app.application} • {sites}"
            title = QLabel(display_title[:38], row_widget)
            title.setObjectName("cardTitle")
            bucket = classify_productivity(app.dominant_category)
            sub = QLabel(
                f"{category_label(app.dominant_category)} • {bucket.title()}",
                row_widget,
            )
            sub.setObjectName("mutedText")
            name_col.addWidget(title)
            name_col.addWidget(sub)
            dur = QLabel(format_duration(app.total_seconds), row_widget)
            dur.setObjectName("cardTitle")
            row.addLayout(name_col, 1)
            row.addWidget(dur)
            self._apps_layout.addWidget(row_widget)

    def _render_insights(self, insights: list[DashboardInsight]) -> None:
        self._clear_layout(self._insights_layout)
        if not insights:
            empty = QLabel(
                "Insights appear once real observations are recorded.",
                self._insights_host,
            )
            empty.setWordWrap(True)
            empty.setStyleSheet(
                f"color: {self._palette.text_muted}; font-size: 11px; background: transparent;"
            )
            self._insights_layout.addWidget(empty)
            return

        for insight in insights[:3]:
            box = QFrame(self._insights_host)
            box.setObjectName("mutedCard")
            col = QVBoxLayout(box)
            col.setContentsMargins(12, 10, 12, 10)
            col.setSpacing(4)
            top = QHBoxLayout()
            tag = BasisTag(insight.basis, box)
            top.addWidget(tag)
            top.addStretch(1)
            col.addLayout(top)
            title = QLabel(insight.title, box)
            title.setWordWrap(True)
            title.setObjectName("cardTitle")
            detail = QLabel(insight.detail, box)
            detail.setWordWrap(True)
            detail.setObjectName("mutedText")
            col.addWidget(title)
            col.addWidget(detail)
            self._insights_layout.addWidget(box)
