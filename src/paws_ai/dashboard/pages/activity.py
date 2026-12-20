"""Activity page: charts, chronological timeline (no OCR text), and app breakdown."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from paws_ai.core.taxonomy import category_label
from paws_ai.dashboard.components import (
    CategoryBarChart,
    DailyUsageChart,
    MetricTile,
    SurfaceCard,
    format_duration,
)
from paws_ai.dashboard.data import AppUsageSummary, DaySnapshot, TimelineEntry
from paws_ai.dashboard.themes import ThemePalette
from paws_ai.monitoring.browser.models import site_display_name


class ActivityPage(QScrollArea):
    """Detailed activity view preserving ``act_timeline``, charts, and ``act_productive``."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self._entries: list[TimelineEntry] = []

        content = QWidget(self)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 4, 4, 12)
        layout.setSpacing(16)

        metric_row = QHBoxLayout()
        metric_row.setSpacing(12)
        self.act_productive = MetricTile("Productive", "No data yet", parent=content)
        self.act_active = MetricTile("Active Time", "No data yet", parent=content)
        self.act_switches = MetricTile("Context Switches", "—", parent=content)
        self.act_idle = MetricTile("Idle Time", "—", parent=content)
        metric_row.addWidget(self.act_productive, 1)
        metric_row.addWidget(self.act_active, 1)
        metric_row.addWidget(self.act_switches, 1)
        metric_row.addWidget(self.act_idle, 1)
        layout.addLayout(metric_row)

        charts_row = QHBoxLayout()
        charts_row.setSpacing(16)
        cat_card = SurfaceCard(content, padding=18)
        cat_card.add_header("Category Distribution", "Zero-value categories omitted")
        self.act_category_chart = CategoryBarChart(cat_card)
        cat_card.body_layout.addWidget(self.act_category_chart)

        daily_card = SurfaceCard(content, padding=18)
        daily_card.add_header("Daily Active Time", "Stored summaries & live today")
        self.act_daily_chart = DailyUsageChart(daily_card)
        daily_card.body_layout.addWidget(self.act_daily_chart)

        charts_row.addWidget(cat_card, 1)
        charts_row.addWidget(daily_card, 1)
        layout.addLayout(charts_row)

        tables_row = QHBoxLayout()
        tables_row.setSpacing(16)

        timeline_card = SurfaceCard(content, padding=18)
        timeline_card.add_header(
            "Activity Timeline",
            "Chronological observations (OCR text is never shown)",
        )
        self.act_timeline = QTableWidget(0, 6, timeline_card)
        self.act_timeline.setHorizontalHeaderLabels(
            ["Time", "Activity / Application", "Category", "Duration", "Confidence", "Source"]
        )
        self.act_timeline.setAlternatingRowColors(True)
        self.act_timeline.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.act_timeline.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.act_timeline.verticalHeader().setVisible(False)
        thdr = self.act_timeline.horizontalHeader()
        thdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        thdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        thdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        thdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        thdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        thdr.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        self.act_timeline.setMinimumHeight(240)
        self.act_timeline.currentCellChanged.connect(self._on_timeline_row_selected)
        timeline_card.body_layout.addWidget(self.act_timeline)

        apps_card = SurfaceCard(content, padding=18)
        apps_card.add_header(
            "Applications Breakdown",
            "Productive / neutral / unproductive by observed evidence",
        )
        self.app_table = QTableWidget(0, 5, apps_card)
        self.app_table.setHorizontalHeaderLabels(["App", "Category", "Prod.", "Neutral", "Unprod."])
        self.app_table.setAlternatingRowColors(True)
        self.app_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.app_table.verticalHeader().setVisible(False)
        hdr = self.app_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in (1, 2, 3, 4):
            hdr.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.app_table.setMinimumHeight(240)
        apps_card.body_layout.addWidget(self.app_table)

        tables_row.addWidget(timeline_card, 1)
        tables_row.addWidget(apps_card, 1)
        layout.addLayout(tables_row, 1)

        self.detail_card = SurfaceCard(content, padding=16)
        self.detail_card.add_header(
            "Classification Details",
            "Why this activity was classified (raw OCR text is never displayed)",
        )
        self.detail_summary = QLabel(
            "Select any row in the Activity Timeline to inspect why it was classified "
            "(raw OCR text is never displayed).",
            self.detail_card,
        )
        self.detail_summary.setObjectName("cardTitle")
        self.detail_summary.setWordWrap(True)
        self.detail_meta = QLabel("", self.detail_card)
        self.detail_meta.setObjectName("mutedText")
        self.detail_meta.setWordWrap(True)
        self.detail_reason = QLabel("", self.detail_card)
        self.detail_reason.setObjectName("bodyText")
        self.detail_reason.setWordWrap(True)
        self.detail_evidence = QLabel("", self.detail_card)
        self.detail_evidence.setObjectName("mutedText")
        self.detail_evidence.setWordWrap(True)
        self.detail_card.body_layout.addWidget(self.detail_summary)
        self.detail_card.body_layout.addWidget(self.detail_meta)
        self.detail_card.body_layout.addWidget(self.detail_reason)
        self.detail_card.body_layout.addWidget(self.detail_evidence)
        layout.addWidget(self.detail_card)

        self.setWidget(content)

    def _on_timeline_row_selected(
        self, row: int, _col: int = 0, _prev_row: int = -1, _prev_col: int = -1
    ) -> None:
        if row < 0 or row >= len(self._entries):
            self.detail_summary.setText(
                "Select any row in the Activity Timeline to inspect why it was classified "
                "(raw OCR text is never displayed)."
            )
            self.detail_meta.clear()
            self.detail_reason.clear()
            self.detail_evidence.clear()
            return
        entry = self._entries[row]
        secondary = (
            f"  /  {entry.secondary_category.replace('_', ' ').title()}"
            if entry.secondary_category
            else ""
        )
        self.detail_summary.setText(f"{entry.application}  →  {entry.category_label}{secondary}")
        conf_text = "Idle" if entry.is_idle else f"{int(round(entry.confidence * 100))}%"
        meta_parts = [f"Source: {entry.source_label}", f"Confidence: {conf_text}"]
        if entry.domain:
            meta_parts.append(f"Website: {entry.domain}")
        if entry.learning_mode:
            meta_parts.append(f"Learning Mode: {entry.learning_mode.title()}")
        if entry.topic:
            meta_parts.append(f"Topic: {entry.topic}")
        if entry.observation_count > 1:
            meta_parts.append(f"Samples: {entry.observation_count}")
        self.detail_meta.setText("  •  ".join(meta_parts))
        self.detail_reason.setText(
            f"Reason: {entry.reason}" if entry.reason else "Reason: Not recorded for this row."
        )
        self.detail_evidence.setText(
            f"Signals: {entry.evidence}"
            if entry.evidence
            else "Signals: None recorded (privacy-safe)."
        )

    def apply_theme(self, palette: ThemePalette) -> None:
        self.act_category_chart.apply_theme(palette)
        self.act_daily_chart.apply_theme(palette)

    def update_view(
        self,
        *,
        day_snapshot: DaySnapshot | None,
        daily_bars: list[tuple[str, float]],
        timeline: list[tuple[str, str, float, bool]],
        rich_timeline: list[TimelineEntry],
        apps: list[AppUsageSummary],
        context_switches: int = 0,
    ) -> None:
        if day_snapshot is None or (
            day_snapshot.active_seconds <= 0.0 and day_snapshot.idle_seconds <= 0.0
        ):
            self.act_productive.set_value("No data yet", "")
            self.act_active.set_value("No data yet", "")
            self.act_switches.set_value("—", "")
            self.act_idle.set_value("—", "")
            self.act_category_chart.set_data({})
        else:
            self.act_productive.set_value(
                format_duration(day_snapshot.productive_seconds),
                "Live" if day_snapshot.source == "live" else "Summary",
            )
            self.act_active.set_value(format_duration(day_snapshot.active_seconds), "")
            self.act_switches.set_value(str(context_switches or day_snapshot.context_switch_count))
            self.act_idle.set_value(format_duration(day_snapshot.idle_seconds), "")
            self.act_category_chart.set_data(day_snapshot.category_seconds)

        self.act_daily_chart.set_data(daily_bars)

        self._entries = list(rich_timeline)
        if rich_timeline:
            self.act_timeline.setRowCount(len(rich_timeline))
            for row, entry in enumerate(rich_timeline):
                self.act_timeline.setItem(row, 0, QTableWidgetItem(entry.time_range_str))
                display_app = entry.activity_label or (
                    f"{site_display_name(entry.domain)} ({entry.application})"
                    if entry.domain
                    else entry.application
                )
                self.act_timeline.setItem(row, 1, QTableWidgetItem(display_app))
                display_cat = (
                    f"{entry.category_label} / {entry.learning_mode.title()}"
                    if entry.learning_mode and not entry.is_idle
                    else entry.category_label
                )
                self.act_timeline.setItem(row, 2, QTableWidgetItem(display_cat))
                self.act_timeline.setItem(
                    row, 3, QTableWidgetItem(format_duration(entry.duration_seconds))
                )
                conf_text = "Idle" if entry.is_idle else f"{int(round(entry.confidence * 100))}%"
                self.act_timeline.setItem(row, 4, QTableWidgetItem(conf_text))
                self.act_timeline.setItem(row, 5, QTableWidgetItem(entry.source_label))
        else:
            self.act_timeline.setRowCount(len(timeline))
            for row, (time_str, cat, seconds, is_idle) in enumerate(timeline):
                self.act_timeline.setItem(row, 0, QTableWidgetItem(time_str))
                self.act_timeline.setItem(row, 1, QTableWidgetItem("—"))
                self.act_timeline.setItem(
                    row, 2, QTableWidgetItem("Idle" if is_idle else category_label(cat))
                )
                self.act_timeline.setItem(row, 3, QTableWidgetItem(format_duration(seconds)))
                self.act_timeline.setItem(row, 4, QTableWidgetItem("Idle" if is_idle else "—"))
                self.act_timeline.setItem(row, 5, QTableWidgetItem("Idle" if is_idle else "—"))
        current_row = self.act_timeline.currentRow()
        if 0 <= current_row < len(self._entries):
            self._on_timeline_row_selected(current_row)
        else:
            self._on_timeline_row_selected(-1)

        self.app_table.setRowCount(len(apps))
        for row, app in enumerate(apps):
            app_label = app.application
            if app.top_domains:
                sites = ", ".join(site_display_name(d) for d in app.top_domains[:2])
                app_label = f"{app.application} • {sites}"
            self.app_table.setItem(row, 0, QTableWidgetItem(app_label))
            self.app_table.setItem(row, 1, QTableWidgetItem(category_label(app.dominant_category)))
            self.app_table.setItem(
                row, 2, QTableWidgetItem(format_duration(app.productive_seconds))
            )
            self.app_table.setItem(row, 3, QTableWidgetItem(format_duration(app.neutral_seconds)))
            self.app_table.setItem(
                row, 4, QTableWidgetItem(format_duration(app.unproductive_seconds))
            )
