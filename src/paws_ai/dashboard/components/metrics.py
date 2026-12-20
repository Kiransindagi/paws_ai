"""Metric tiles and hero overview card with explicit empty/measured states."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from paws_ai.dashboard.data import DaySnapshot


def format_duration(seconds: float) -> str:
    """Format seconds into compact human-readable duration (e.g., '0m', '2m', '1h 02m')."""
    total = int(max(0.0, seconds))
    hours, remainder = divmod(total, 3600)
    minutes = remainder // 60
    return f"{hours}h {minutes:02d}m" if hours else f"{minutes}m"


class MetricTile(QFrame):
    """Compact metric card preserving existing ``value_label`` / ``_target_value`` contracts."""

    def __init__(
        self,
        title: str,
        value: str = "No data yet",
        subtitle: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("metricTile")
        self._target_value = value
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(2)

        self._title_label = QLabel(title, self)
        self._title_label.setObjectName("metricTitle")
        self.value_label = QLabel(value, self)
        self.value_label.setObjectName("metricValue")
        self._value_label = self.value_label
        self.subtitle_label = QLabel(subtitle, self)
        self.subtitle_label.setObjectName("metricSub")
        self.subtitle_label.setVisible(bool(subtitle))

        layout.addWidget(self._title_label)
        layout.addWidget(self.value_label)
        layout.addWidget(self.subtitle_label)

    def set_value(self, value: str, subtitle: str | None = None) -> None:
        self._target_value = value
        self.value_label.setText(value)
        if subtitle is not None:
            self.subtitle_label.setText(subtitle)
            self.subtitle_label.setVisible(bool(subtitle))


class _HeroSubPill(QFrame):
    """Rounded translucent breakdown pill placed along the hero card's lower edge."""

    def __init__(self, title: str, value: str = "—", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("heroSubPill")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(2)
        self._title = QLabel(title, self)
        self._title.setStyleSheet(
            "color: #D1D5DB; font-size: 10px; font-weight: 600; background: transparent;"
        )
        self._value = QLabel(value, self)
        self._value.setStyleSheet(
            "color: #FFFFFF; font-size: 14px; font-weight: 700; background: transparent;"
        )
        layout.addWidget(self._title)
        layout.addWidget(self._value)

    @property
    def value_label(self) -> QLabel:
        return self._value

    def set_value(self, value: str) -> None:
        self._value.setText(value)


class HeroOverviewCard(QFrame):
    """Primary editorial Overview card mirroring the reference's main feature card."""

    view_activity_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("heroCard")
        self.setMinimumHeight(210)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        top_row = QHBoxLayout()
        self._score_pill = QLabel("No data yet", self)
        self._score_pill.setStyleSheet(
            "background-color: rgba(255, 255, 255, 0.92); color: #111214; "
            "border-radius: 14px; padding: 5px 12px; font-size: 11px; font-weight: 700;"
        )
        self._source_badge = QLabel("Measured", self)
        self._source_badge.setStyleSheet(
            "color: #D1D5DB; font-size: 11px; font-weight: 600; background: transparent;"
        )
        top_row.addWidget(self._score_pill, 0, Qt.AlignmentFlag.AlignLeft)
        top_row.addStretch(1)
        top_row.addWidget(self._source_badge, 0, Qt.AlignmentFlag.AlignRight)
        layout.addLayout(top_row)

        layout.addStretch(1)

        mid_row = QHBoxLayout()
        mid_row.setSpacing(16)
        title_col = QVBoxLayout()
        title_col.setSpacing(4)
        self._caption = QLabel("Today's Monitored Focus", self)
        self._caption.setStyleSheet(
            "color: #D1D5DB; font-size: 12px; font-weight: 500; background: transparent;"
        )
        self._headline = QLabel("No data yet", self)
        self._headline.setStyleSheet(
            "color: #FFFFFF; font-size: 32px; font-weight: 700; background: transparent;"
        )
        self._subline = QLabel(
            "Enable monitoring to measure real desktop activity locally.",
            self,
        )
        self._subline.setWordWrap(True)
        self._subline.setStyleSheet(
            "color: #D1D5DB; font-size: 12px; background: transparent;"
        )
        title_col.addWidget(self._caption)
        title_col.addWidget(self._headline)
        title_col.addWidget(self._subline)

        self._cta_button = QPushButton("View Activity", self)
        self._cta_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cta_button.setStyleSheet(
            "QPushButton { background-color: #FFFFFF; color: #111214; border: none; "
            "border-radius: 18px; padding: 9px 18px; font-size: 12px; font-weight: 700; }"
            "QPushButton:hover { background-color: #F3F4F6; }"
        )
        self._cta_button.clicked.connect(self.view_activity_requested.emit)

        mid_row.addLayout(title_col, 1)
        mid_row.addWidget(self._cta_button, 0, Qt.AlignmentFlag.AlignBottom)
        layout.addLayout(mid_row)

        self._progress = QProgressBar(self)
        self._progress.setFixedHeight(6)
        self._progress.setTextVisible(False)
        self._progress.setRange(0, 100)
        self._progress.setValue(0)
        self._progress.setStyleSheet(
            "QProgressBar { background-color: rgba(255, 255, 255, 0.16); border: none; "
            "border-radius: 3px; }"
            "QProgressBar::chunk { background-color: #FFFFFF; border-radius: 3px; }"
        )
        layout.addWidget(self._progress)

        pills_row = QHBoxLayout()
        pills_row.setSpacing(10)
        self._productive_pill = _HeroSubPill("Productive", "No data yet", self)
        self._neutral_pill = _HeroSubPill("Neutral", "—", self)
        self._unproductive_pill = _HeroSubPill("Unproductive", "—", self)
        self._summary_pill = _HeroSubPill("Summary", "None yet", self)
        pills_row.addWidget(self._productive_pill, 1)
        pills_row.addWidget(self._neutral_pill, 1)
        pills_row.addWidget(self._unproductive_pill, 1)
        pills_row.addWidget(self._summary_pill, 1)
        layout.addLayout(pills_row)

    def set_snapshot(
        self,
        day: DaySnapshot | None,
        *,
        focus_target_minutes: int = 180,
    ) -> None:
        if day is None or (day.active_seconds <= 0.0 and day.idle_seconds <= 0.0):
            self._score_pill.setText("No data yet")
            self._source_badge.setText("Waiting")
            self._headline.setText("No data yet")
            self._subline.setText(
                "No observations or summary recorded for this date. "
                "Monitoring remains local and opt-in."
            )
            self._progress.setValue(0)
            self._productive_pill.set_value("No data yet")
            self._neutral_pill.set_value("—")
            self._unproductive_pill.set_value("—")
            self._summary_pill.set_value("None yet")
            return

        total_active = day.active_seconds
        productive = day.productive_seconds
        neutral = day.neutral_seconds
        unproductive = day.unproductive_seconds

        if total_active > 0.0:
            score = int(round((productive / total_active) * 100))
            self._score_pill.setText(f"{score}% Productive")
        else:
            self._score_pill.setText("Idle only")

        source_label = "Live Today" if day.source == "live" else "Saved Summary"
        self._source_badge.setText(source_label)
        self._headline.setText(format_duration(total_active))

        target_seconds = max(60, focus_target_minutes * 60)
        pct_goal = int(min(100, round((productive / target_seconds) * 100)))
        self._progress.setValue(pct_goal)
        self._subline.setText(
            f"{format_duration(productive)} of {format_duration(target_seconds)} "
            f"focus target ({pct_goal}%)  •  {format_duration(day.idle_seconds)} idle"
        )

        self._productive_pill.set_value(format_duration(productive))
        self._neutral_pill.set_value(format_duration(neutral))
        self._unproductive_pill.set_value(format_duration(unproductive))
        self._summary_pill.set_value(
            "Live" if day.source == "live" else day.ai_status.replace("_", " ").title()
        )
