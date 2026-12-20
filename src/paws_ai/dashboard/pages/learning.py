"""Learning page: passive/active/applied/research tracker, subjects, and coaching."""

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

from paws_ai.dashboard.components import (
    BasisTag,
    CategoryBarChart,
    MetricTile,
    SurfaceCard,
    format_duration,
)
from paws_ai.dashboard.themes import LIGHT_THEME, ThemePalette
from paws_ai.intelligence.coaching import CoachReport
from paws_ai.intelligence.learning import LearningReport


def _source_display(source: str) -> str:
    norm = source.strip().lower()
    if norm == "local_model":
        return "Local AI"
    if norm == "cloud_model":
        return "Cloud AI"
    if norm == "context":
        return "Context"
    if norm == "fallback":
        return "Fallback"
    return "Rule-based"


class LearningPage(QScrollArea):
    """Dedicated Learning Intelligence dashboard page (never claims topic mastery)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self._palette: ThemePalette = LIGHT_THEME

        content = QWidget(self)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 4, 4, 12)
        layout.setSpacing(16)

        metric_row = QHBoxLayout()
        metric_row.setSpacing(12)
        self.learn_total = MetricTile("Total Learning", "No data yet", parent=content)
        self.learn_ratio = MetricTile("Practice / Passive", "—", parent=content)
        self.learn_consistency = MetricTile("Weekly Consistency", "0 / 7 days", parent=content)
        self.learn_subjects = MetricTile("Subjects / Switches", "—", parent=content)
        metric_row.addWidget(self.learn_total, 1)
        metric_row.addWidget(self.learn_ratio, 1)
        metric_row.addWidget(self.learn_consistency, 1)
        metric_row.addWidget(self.learn_subjects, 1)
        layout.addLayout(metric_row)

        middle_row = QHBoxLayout()
        middle_row.setSpacing(16)

        modes_card = SurfaceCard(content, padding=18)
        modes_card.add_header(
            "Learning Modes Breakdown",
            "Passive tutorials, active practice, applied building, and research",
        )
        self.modes_chart = CategoryBarChart(modes_card)
        self.modes_chart.setMinimumHeight(180)
        modes_card.body_layout.addWidget(self.modes_chart)

        subjects_card = SurfaceCard(content, padding=18)
        subjects_card.add_header(
            "Subjects Studied",
            "Observed topic durations (mastery is never inferred)",
        )
        self._subjects_host = QWidget(subjects_card)
        self._subjects_layout = QVBoxLayout(self._subjects_host)
        self._subjects_layout.setContentsMargins(0, 0, 0, 0)
        self._subjects_layout.setSpacing(8)
        subjects_card.body_layout.addWidget(self._subjects_host)
        subjects_card.body_layout.addStretch(1)

        middle_row.addWidget(modes_card, 1)
        middle_row.addWidget(subjects_card, 1)
        layout.addLayout(middle_row)

        lower_row = QHBoxLayout()
        lower_row.setSpacing(16)

        timeline_card = SurfaceCard(content, padding=18)
        timeline_card.add_header(
            "Learning Timeline",
            "Chronological learning observations (OCR text is never shown)",
        )
        self.learn_timeline = QTableWidget(0, 6, timeline_card)
        self.learn_timeline.setHorizontalHeaderLabels(
            ["Time", "Application", "Mode", "Topic", "Duration", "Source"]
        )
        self.learn_timeline.setAlternatingRowColors(True)
        self.learn_timeline.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.learn_timeline.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.learn_timeline.verticalHeader().setVisible(False)
        hdr = self.learn_timeline.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        self.learn_timeline.setMinimumHeight(220)
        timeline_card.body_layout.addWidget(self.learn_timeline)

        recs_card = SurfaceCard(content, padding=18)
        recs_card.add_header(
            "Learning Coach Recommendations",
            "Actionable guidance grounded in your measured study balance",
        )
        self._recs_host = QWidget(recs_card)
        self._recs_layout = QVBoxLayout(self._recs_host)
        self._recs_layout.setContentsMargins(0, 0, 0, 0)
        self._recs_layout.setSpacing(10)
        recs_card.body_layout.addWidget(self._recs_host)
        recs_card.body_layout.addStretch(1)

        lower_row.addWidget(timeline_card, 3)
        lower_row.addWidget(recs_card, 2)
        layout.addLayout(lower_row, 1)

        self.setWidget(content)

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.modes_chart.apply_theme(palette)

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

    def update_view(
        self,
        *,
        learning: LearningReport | None,
        coach: CoachReport | None = None,
    ) -> None:
        if learning is None or not learning.has_data:
            self.learn_total.set_value("No data yet", "No learning sessions recorded")
            self.learn_ratio.set_value("—", "Needs passive + practice data")
            active_days = learning.daily_active_days_last_7 if learning is not None else 0
            pct = int(round((learning.weekly_consistency_ratio if learning else 0.0) * 100))
            self.learn_consistency.set_value(f"{active_days} / 7 days", f"{pct}% of last week")
            self.learn_subjects.set_value("—", "")
            self.modes_chart.set_data({})
            self.learn_timeline.setRowCount(0)
            self._render_subjects({})
            self._render_recommendations(coach)
            return

        self.learn_total.set_value(
            format_duration(learning.total_learning_seconds),
            f"{format_duration(learning.research_seconds)} research",
        )
        practice = learning.active_seconds + learning.applied_seconds
        if learning.learning_to_implementation_ratio is None:
            ratio_text = "—"
            ratio_sub = f"{format_duration(practice)} practice (no tutorials)"
        else:
            ratio_text = f"{learning.learning_to_implementation_ratio:.2f}x"
            ratio_sub = (
                f"{format_duration(learning.passive_seconds)} passive vs "
                f"{format_duration(practice)} practice"
            )
        self.learn_ratio.set_value(ratio_text, ratio_sub)

        pct = int(round(learning.weekly_consistency_ratio * 100))
        self.learn_consistency.set_value(
            f"{learning.daily_active_days_last_7} / 7 days",
            f"{pct}% active days",
        )
        self.learn_subjects.set_value(
            str(len(learning.subject_durations)),
            f"{learning.subject_switches} subject switch(es)",
        )

        modes_data: dict[str, float] = {}
        if learning.passive_seconds > 0:
            modes_data["Passive"] = learning.passive_seconds
        if learning.active_seconds > 0:
            modes_data["Active"] = learning.active_seconds
        if learning.applied_seconds > 0:
            modes_data["Applied"] = learning.applied_seconds
        if learning.research_seconds > 0:
            modes_data["Research"] = learning.research_seconds
        self.modes_chart.set_data(modes_data)

        self._render_subjects(learning.subject_durations)

        self.learn_timeline.setRowCount(len(learning.timeline))
        for row, entry in enumerate(learning.timeline):
            self.learn_timeline.setItem(row, 0, QTableWidgetItem(entry.time_str))
            self.learn_timeline.setItem(row, 1, QTableWidgetItem(entry.application))
            self.learn_timeline.setItem(row, 2, QTableWidgetItem(entry.learning_mode.title()))
            self.learn_timeline.setItem(row, 3, QTableWidgetItem(entry.topic or "—"))
            self.learn_timeline.setItem(
                row, 4, QTableWidgetItem(format_duration(entry.duration_seconds))
            )
            self.learn_timeline.setItem(row, 5, QTableWidgetItem(_source_display(entry.source)))

        self._render_recommendations(coach)

    def _render_subjects(self, subjects: dict[str, float]) -> None:
        self._clear_layout(self._subjects_layout)
        if not subjects:
            empty = QLabel(
                "No subjects recorded yet for this date.",
                self._subjects_host,
            )
            empty.setWordWrap(True)
            empty.setStyleSheet(
                f"font-size: 12px; color: {self._palette.text_muted}; background: transparent;"
            )
            self._subjects_layout.addWidget(empty)
            return

        total = sum(subjects.values()) or 1.0
        for subject, secs in list(subjects.items())[:8]:
            row_card = QFrame(self._subjects_host)
            row_card.setObjectName("mutedCard")
            row = QHBoxLayout(row_card)
            row.setContentsMargins(12, 8, 12, 8)
            row.setSpacing(8)
            name = QLabel(subject, row_card)
            name.setStyleSheet("font-size: 12px; font-weight: 600; background: transparent;")
            pct = int(round((secs / total) * 100))
            meta = QLabel(f"{format_duration(secs)} ({pct}%)", row_card)
            meta.setStyleSheet(
                f"font-size: 11px; color: {self._palette.text_muted}; background: transparent;"
            )
            row.addWidget(name, 1)
            row.addWidget(meta)
            self._subjects_layout.addWidget(row_card)

    def _render_recommendations(self, coach: CoachReport | None) -> None:
        self._clear_layout(self._recs_layout)
        recs = coach.learning_recommendations if coach is not None else []
        if not recs:
            empty = QLabel(
                "No learning recommendations for this date yet. Record tutorial, "
                "practice, or research sessions to unlock tailored suggestions.",
                self._recs_host,
            )
            empty.setWordWrap(True)
            empty.setStyleSheet(
                f"font-size: 12px; color: {self._palette.text_muted}; background: transparent;"
            )
            self._recs_layout.addWidget(empty)
            return

        for item in recs:
            card = QFrame(self._recs_host)
            card.setObjectName("mutedCard")
            row = QHBoxLayout(card)
            row.setContentsMargins(12, 10, 12, 10)
            row.setSpacing(10)
            row.addWidget(BasisTag(item.basis, card), 0, Qt.AlignmentFlag.AlignTop)
            col = QVBoxLayout()
            col.setSpacing(2)
            text = QLabel(item.text, card)
            text.setWordWrap(True)
            text.setStyleSheet("font-size: 12px; font-weight: 600; background: transparent;")
            ev = QLabel(item.evidence_ref, card)
            ev.setWordWrap(True)
            ev.setStyleSheet(
                f"font-size: 11px; color: {self._palette.text_muted}; background: transparent;"
            )
            col.addWidget(text)
            col.addWidget(ev)
            row.addLayout(col, 1)
            self._recs_layout.addWidget(card)
