"""Overview page: asymmetric 3-column bento dashboard inspired by the reference."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt, Signal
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

        content = QWidget(self)
        grid = QHBoxLayout(content)
        grid.setContentsMargins(0, 2, 2, 8)
        grid.setSpacing(12)

        # ── Column 1 (Hero + Metric Tiles + Top Apps & Categories) ──
        col1 = QVBoxLayout()
        col1.setSpacing(12)

        self.hero_card = HeroOverviewCard(content)
        self.hero_card.view_activity_requested.connect(lambda: self.navigate_requested.emit(1))
        col1.addWidget(self.hero_card)

        metric_row = QHBoxLayout()
        metric_row.setSpacing(8)
        self.ov_active = MetricTile("Active", "No data yet", parent=content)
        self.ov_productive = MetricTile("Productive", "No data yet", parent=content)
        self.ov_summary = MetricTile("Summary", "None yet", parent=content)
        self.ov_monitoring = MetricTile("Monitoring", "Off", parent=content)
        metric_row.addWidget(self.ov_active, 1)
        metric_row.addWidget(self.ov_productive, 1)
        metric_row.addWidget(self.ov_summary, 1)
        metric_row.addWidget(self.ov_monitoring, 1)
        col1.addLayout(metric_row)

        lower_row = QHBoxLayout()
        lower_row.setSpacing(12)

        see_apps_btn = QPushButton("See All", content)
        see_apps_btn.setObjectName("linkButton")
        see_apps_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        see_apps_btn.clicked.connect(lambda: self.navigate_requested.emit(1))
        self._apps_card = SurfaceCard(content, padding=14)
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

        self._cats_card = SurfaceCard(content, padding=14)
        self._cats_card.add_header("Categories", "By activity")
        self.category_chart = CategoryBarChart(self._cats_card, compact=True)
        self.category_chart.setMinimumHeight(140)
        self._cats_card.body_layout.addWidget(self.category_chart, 1)

        lower_row.addWidget(self._apps_card, 1)
        lower_row.addWidget(self._cats_card, 1)
        col1.addLayout(lower_row, 1)

        # ── Column 2 (7-Day Trend + Dark Focus Card + Key Insights) ──
        col2 = QVBoxLayout()
        col2.setSpacing(12)

        self._trend_card = SurfaceCard(content, padding=14)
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

        self.focus_card = DarkFocusCard(content)
        col2.addWidget(self.focus_card)

        see_insights_btn = QPushButton("See All", content)
        see_insights_btn.setObjectName("linkButton")
        see_insights_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        see_insights_btn.clicked.connect(lambda: self.navigate_requested.emit(2))
        self._insights_card = SurfaceCard(content, padding=14)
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

        # ── Column 3 (Calendar + Daily Goals) ──
        col3 = QVBoxLayout()
        col3.setSpacing(12)

        self.calendar_card = MiniMonthCalendarCard(content)
        self.calendar_card.date_selected.connect(self.date_selected.emit)
        col3.addWidget(self.calendar_card)

        self.goals_card = DailyGoalsCard(content)
        col3.addWidget(self.goals_card, 1)

        grid.addLayout(col1, 44)
        grid.addLayout(col2, 31)
        grid.addLayout(col3, 25)

        self.setWidget(content)

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.category_chart.apply_theme(palette)
        self.trend_chart.apply_theme(palette)
        self.focus_card.apply_theme(palette)
        self.calendar_card.apply_theme(palette)
        self.goals_card.apply_theme(palette)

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
    ) -> None:
        self.hero_card.set_snapshot(day_snapshot, focus_target_minutes=focus_target_minutes)

        if day_snapshot is None or (
            day_snapshot.active_seconds <= 0.0 and day_snapshot.idle_seconds <= 0.0
        ):
            self.ov_active.set_value("No data yet", "No observations")
            self.ov_productive.set_value("No data yet", "No observations")
            self.ov_summary.set_value("None yet", "Waiting for day")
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
            title = QLabel(app.application[:22], row_widget)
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
