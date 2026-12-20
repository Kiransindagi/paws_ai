"""Reusable Linear/Raycast-inspired design system components for PAWS AI."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from paws_ai.dashboard.charts import CategoryBarChart, Sparkline

# Design tokens
BG_BASE = "#0B0D12"
BG_SIDEBAR = "#0E1118"
BG_SURFACE = "#121620"
BG_SURFACE_ELEVATED = "#161B27"
BORDER_SUBTLE = "rgba(255, 255, 255, 0.08)"
BORDER_HOVER = "rgba(255, 255, 255, 0.14)"

TEXT_PRIMARY = "#F3F4F6"
TEXT_SECONDARY = "#9CA3AF"
TEXT_MUTED = "#6B7280"

ACCENT_BLUE = "#3B82F6"
ACCENT_GREEN = "#10B981"
ACCENT_AMBER = "#F59E0B"
ACCENT_ROSE = "#F43F5E"
ACCENT_VIOLET = "#8B5CF6"
ACCENT_CYAN = "#06B6D4"


class PremiumCard(QFrame):
    """Layered dark surface card with subtle 1px border and clean padding."""

    def __init__(
        self,
        elevated: bool = False,
        padding: int = 18,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        bg = BG_SURFACE_ELEVATED if elevated else BG_SURFACE
        self.setStyleSheet(
            f"PremiumCard {{"
            f"  background-color: {bg};"
            f"  border: 1px solid {BORDER_SUBTLE};"
            f"  border-radius: 12px;"
            f"}}"
        )
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(padding, padding, padding, padding)
        self._layout.setSpacing(10)

    def body_layout(self) -> QVBoxLayout:
        return self._layout


class StatusIndicator(QWidget):
    """Compact status pill with colored dot and label."""

    def __init__(
        self,
        text: str = "Inactive",
        color: str = TEXT_MUTED,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 4, 10, 4)
        layout.setSpacing(6)

        self._dot = QLabel("●")
        self._dot.setStyleSheet(
            "color: " + color + "; font-size: 9px; background: transparent; border: none;"
        )
        self._label = QLabel(text)
        self._label.setStyleSheet(
            "color: " + TEXT_PRIMARY
            + "; font-size: 12px; font-weight: 600; background: transparent; border: none;"
        )
        # Expose for test compatibility
        self.value_label = self._label
        layout.addWidget(self._dot)
        layout.addWidget(self._label)
        self.setStyleSheet(
            "background-color: rgba(255, 255, 255, 0.04);"
            "border: 1px solid " + BORDER_SUBTLE + ";"
            "border-radius: 12px;"
        )

    def set_status(self, text: str, color: str) -> None:
        self._dot.setStyleSheet(
            "color: " + color + "; font-size: 9px; background: transparent; border: none;"
        )
        self._label.setText(text)


class MetricCard(PremiumCard):
    """KPI card with label, tabular numerical value, supporting text, optional delta, and sparkline."""

    def __init__(
        self,
        title: str,
        value: str = "—",
        subtitle: str = "",
        accent_color: str = ACCENT_BLUE,
        show_sparkline: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(elevated=False, padding=16, parent=parent)
        self._accent = accent_color

        top = QHBoxLayout()
        top.setSpacing(8)
        self._title_label = QLabel(title)
        self._title_label.setStyleSheet(
            "color: " + TEXT_SECONDARY
            + "; font-size: 12px; font-weight: 500; background: transparent; border: none;"
        )
        top.addWidget(self._title_label)
        top.addStretch(1)

        self._delta_label = QLabel("")
        self._delta_label.setVisible(False)
        self._delta_label.setStyleSheet(
            "font-size: 11px; font-weight: 600; padding: 2px 6px; border-radius: 6px; "
            "background-color: rgba(255,255,255,0.05); color: "
            + TEXT_SECONDARY
            + "; border: none;"
        )
        top.addWidget(self._delta_label)
        self._layout.addLayout(top)

        self._value_label = QLabel(value)
        self._value_label.setStyleSheet(
            "color: " + TEXT_PRIMARY
            + "; font-size: 26px; font-weight: 700; background: transparent; border: none;"
        )
        # Expose for test compatibility
        self.value_label = self._value_label
        self._layout.addWidget(self._value_label)

        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self._subtitle_label = QLabel(subtitle)
        self._subtitle_label.setStyleSheet(
            "color: " + TEXT_MUTED + "; font-size: 11px; background: transparent; border: none;"
        )
        self._subtitle_label.setWordWrap(True)
        bottom.addWidget(self._subtitle_label, 1)

        self._sparkline: Sparkline | None = None
        if show_sparkline:
            self._sparkline = Sparkline([], accent_color, 72, 22)
            bottom.addWidget(self._sparkline)
        self._layout.addLayout(bottom)

    def set_value(self, value: str) -> None:
        self._value_label.setText(value)

    def set_subtitle(self, text: str) -> None:
        self._subtitle_label.setText(text)

    def set_delta(self, text: str | None, positive: bool | None = None) -> None:
        if not text:
            self._delta_label.setVisible(False)
            return
        color = ACCENT_GREEN if positive is True else ACCENT_ROSE if positive is False else TEXT_SECONDARY
        self._delta_label.setStyleSheet(
            "font-size: 11px; font-weight: 600; padding: 2px 6px; border-radius: 6px; "
            "background-color: rgba(255,255,255,0.05); color: "
            + color
            + "; border: none;"
        )
        self._delta_label.setText(text)
        self._delta_label.setVisible(True)

    def set_sparkline(self, values: list[float]) -> None:
        if self._sparkline is not None:
            self._sparkline.set_data(values)


class EmptyState(QWidget):
    """Polished empty state with title, description, and optional action button."""

    def __init__(
        self,
        title: str,
        description: str,
        action_text: str | None = None,
        on_action: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 20, 16, 20)
        layout.setSpacing(6)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._title = QLabel(title)
        self._title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._title.setWordWrap(True)
        self._title.setStyleSheet(
            "color: " + TEXT_PRIMARY
            + "; font-size: 14px; font-weight: 600; background: transparent; border: none;"
        )
        layout.addWidget(self._title)

        self._desc = QLabel(description)
        self._desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._desc.setWordWrap(True)
        self._desc.setStyleSheet(
            "color: " + TEXT_MUTED + "; font-size: 12px; background: transparent; border: none;"
        )
        layout.addWidget(self._desc)

        self._action_btn: QPushButton | None = None
        if action_text:
            self._action_btn = QPushButton(action_text)
            self._action_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self._action_btn.setStyleSheet(
                f"QPushButton {{"
                f"  background-color: rgba(59, 130, 246, 0.14);"
                f"  color: {ACCENT_BLUE};"
                f"  border: 1px solid rgba(59, 130, 246, 0.3);"
                f"  border-radius: 8px;"
                f"  padding: 6px 14px;"
                f"  font-size: 12px; font-weight: 600;"
                f"  margin-top: 6px;"
                f"}}"
                f"QPushButton:hover {{ background-color: rgba(59, 130, 246, 0.24); }}"
            )
            if on_action is not None:
                self._action_btn.clicked.connect(on_action)
            layout.addWidget(self._action_btn, 0, Qt.AlignmentFlag.AlignCenter)

    def set_content(self, title: str, description: str) -> None:
        self._title.setText(title)
        self._desc.setText(description)


class SectionHeader(QWidget):
    """Overview command-center header with greeting, date, status, last updated, and refresh."""

    def __init__(self, on_refresh: Callable[[], None], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 4)
        layout.setSpacing(12)

        left = QVBoxLayout()
        left.setSpacing(2)
        self._greeting_label = QLabel(self._compute_greeting())
        self._greeting_label.setStyleSheet(
            f"color: {TEXT_PRIMARY}; font-size: 22px; font-weight: 700; background: transparent;"
        )
        self._date_label = QLabel(date.today().strftime("%A, %B %d, %Y"))
        self._date_label.setStyleSheet(
            f"color: {TEXT_SECONDARY}; font-size: 12px; background: transparent;"
        )
        left.addWidget(self._greeting_label)
        left.addWidget(self._date_label)
        layout.addLayout(left, 1)

        self._status_pill = StatusIndicator("Monitoring Off", TEXT_MUTED)
        layout.addWidget(self._status_pill)

        self._updated_label = QLabel("Updated just now")
        self._updated_label.setStyleSheet(
            f"color: {TEXT_MUTED}; font-size: 11px; background: transparent;"
        )
        layout.addWidget(self._updated_label)

        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_button.setStyleSheet(
            f"QPushButton {{"
            f"  background-color: {BG_SURFACE_ELEVATED};"
            f"  color: {TEXT_PRIMARY};"
            f"  border: 1px solid {BORDER_SUBTLE};"
            f"  border-radius: 8px;"
            f"  padding: 6px 14px;"
            f"  font-size: 12px; font-weight: 600;"
            f"}}"
            f"QPushButton:hover {{ border-color: {BORDER_HOVER}; background-color: #1B2232; }}"
        )
        self.refresh_button.clicked.connect(on_refresh)
        layout.addWidget(self.refresh_button)

    @staticmethod
    def _compute_greeting() -> str:
        hour = datetime.now().hour
        if hour < 12:
            return "Good morning"
        if hour < 17:
            return "Good afternoon"
        return "Good evening"

    def update_state(self, today: date, monitoring_on: bool) -> None:
        self._greeting_label.setText(self._compute_greeting())
        self._date_label.setText(today.strftime("%A, %B %d, %Y"))
        if monitoring_on:
            self._status_pill.set_status("Monitoring Active", ACCENT_GREEN)
        else:
            self._status_pill.set_status("Monitoring Off", TEXT_MUTED)
        self._updated_label.setText(f"Updated {datetime.now().strftime('%H:%M')}")


class ConnectionStatus(PremiumCard):
    """Compact Ollama local AI connection card with model, error, and retry action."""

    def __init__(self, on_retry: Callable[[], None] | None = None, parent: QWidget | None = None) -> None:
        super().__init__(elevated=False, padding=16, parent=parent)

        header = QHBoxLayout()
        title = QLabel("Local AI (Ollama)")
        title.setStyleSheet(
            "color: " + TEXT_PRIMARY
            + "; font-size: 13px; font-weight: 600; background: transparent; border: none;"
        )
        header.addWidget(title)
        header.addStretch(1)

        self._pill = StatusIndicator("Not checked", TEXT_MUTED)
        header.addWidget(self._pill)
        self._layout.addLayout(header)

        self._model_label = QLabel("Model: Not selected")
        self._model_label.setStyleSheet(
            "color: " + TEXT_SECONDARY + "; font-size: 12px; background: transparent; border: none;"
        )
        self._layout.addWidget(self._model_label)

        self._detail_label = QLabel(
            "Local AI is currently unavailable. Activity capture can continue without AI classification."
        )
        self._detail_label.setWordWrap(True)
        self._detail_label.setStyleSheet(
            "color: " + TEXT_MUTED + "; font-size: 11px; background: transparent; border: none;"
        )
        self._layout.addWidget(self._detail_label)

        self._retry_btn = QPushButton("Retry Connection")
        self._retry_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._retry_btn.setStyleSheet(
            f"QPushButton {{"
            f"  background-color: rgba(255, 255, 255, 0.05);"
            f"  color: {TEXT_PRIMARY};"
            f"  border: 1px solid {BORDER_SUBTLE};"
            f"  border-radius: 8px;"
            f"  padding: 5px 12px;"
            f"  font-size: 11px; font-weight: 600;"
            f"}}"
            f"QPushButton:hover {{ border-color: {BORDER_HOVER}; }}"
        )
        if on_retry is not None:
            self._retry_btn.clicked.connect(on_retry)
        self._layout.addWidget(self._retry_btn, 0, Qt.AlignmentFlag.AlignLeft)

    def update_status(
        self,
        *,
        available: bool,
        version: str = "",
        model_name: str = "",
        error: str = "",
        last_inference: str = "",
    ) -> None:
        if available:
            self._pill.set_status(
                "Connected (" + (version or "Ollama") + ")", ACCENT_GREEN
            )
            self._model_label.setText("Model: " + (model_name or "Auto"))
            self._detail_label.setText(
                "Last inference: " + last_inference
                if last_inference
                else "Ready for local activity classification."
            )
            self._retry_btn.setVisible(False)
        else:
            self._pill.set_status("Disconnected", ACCENT_ROSE)
            self._model_label.setText("Model: " + (model_name or "None"))
            msg = error.strip() if error else (
                "Local AI is currently unavailable. "
                "Activity capture can continue without AI classification."
            )
            self._detail_label.setText(msg)
            self._retry_btn.setVisible(True)


class ActivityTimeline(PremiumCard):
    """Activity distribution & category breakdown backed by real SQLite analytics."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(elevated=False, padding=18, parent=parent)

        header = QHBoxLayout()
        title = QLabel("Activity Distribution")
        title.setStyleSheet(
            "color: " + TEXT_PRIMARY
            + "; font-size: 14px; font-weight: 600; background: transparent; border: none;"
        )
        header.addWidget(title)
        header.addStretch(1)
        self._sessions_badge = QLabel("0 sessions")
        self._sessions_badge.setStyleSheet(
            "color: " + TEXT_MUTED + "; font-size: 11px; background: transparent; border: none;"
        )
        header.addWidget(self._sessions_badge)
        self._layout.addLayout(header)

        self._chart = CategoryBarChart()
        self._chart.setMinimumHeight(140)
        self._layout.addWidget(self._chart)

        self._empty = EmptyState(
            "Your timeline will appear as PAWS observes your work.",
            "Enable monitoring to capture activity categories and work sessions.",
        )
        self._layout.addWidget(self._empty)

    def update_data(self, categories: dict[str, float], session_count: int = 0) -> None:
        self._sessions_badge.setText(f"{session_count} session{'s' if session_count != 1 else ''}")
        if not categories:
            self._chart.setVisible(False)
            self._empty.setVisible(True)
        else:
            self._empty.setVisible(False)
            self._chart.setVisible(True)
            self._chart.set_data(categories)


class InsightPanel(PremiumCard):
    """AI daily summary panel with patterns, distractions, and 3 actionable recommendations."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(elevated=False, padding=18, parent=parent)

        header = QHBoxLayout()
        title = QLabel("AI Daily Summary")
        title.setStyleSheet(
            "color: " + TEXT_PRIMARY
            + "; font-size: 14px; font-weight: 600; background: transparent; border: none;"
        )
        header.addWidget(title)
        header.addStretch(1)
        self._date_badge = QLabel("No summary")
        self._date_badge.setStyleSheet(
            "color: " + TEXT_MUTED + "; font-size: 11px; background: transparent; border: none;"
        )
        header.addWidget(self._date_badge)
        self._layout.addLayout(header)

        self.value_label = QLabel("None yet")
        self.value_label.setWordWrap(True)
        self.value_label.setStyleSheet(
            f"color: {TEXT_MUTED}; font-size: 12px; background: transparent; border: none;"
        )
        self._layout.addWidget(self.value_label)

        self._content_widget = QWidget()
        content_layout = QVBoxLayout(self._content_widget)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(6)

        self._summary_label = QLabel("")
        self._summary_label.setWordWrap(True)
        self._summary_label.setStyleSheet(
            f"color: {TEXT_PRIMARY}; font-size: 13px; background: transparent; border: none;"
        )
        content_layout.addWidget(self._summary_label)

        self._recs_label = QLabel("")
        self._recs_label.setWordWrap(True)
        self._recs_label.setStyleSheet(
            f"color: {TEXT_SECONDARY}; font-size: 12px; background: transparent; border: none;"
        )
        content_layout.addWidget(self._recs_label)
        self._layout.addWidget(self._content_widget)

        self._empty = EmptyState(
            "Your productivity journey starts here.",
            "Daily AI insights, patterns, and recommendations will appear once activity is summarized.",
        )
        self._layout.addWidget(self._empty)

    def update_summary(
        self,
        *,
        summary_date: str | None,
        status: str,
        patterns: list[str],
        distractions: list[str],
        recommendations: list[str],
    ) -> None:
        if not summary_date:
            self._date_badge.setText("No summary")
            self._content_widget.setVisible(False)
            self._empty.setVisible(True)
            return

        self._date_badge.setText(summary_date)
        self._empty.setVisible(False)
        self._content_widget.setVisible(True)

        summary_parts = []
        if patterns:
            summary_parts.append(f"Patterns: {' · '.join(patterns[:2])}")
        if distractions:
            summary_parts.append(f"Distractions: {' · '.join(distractions[:2])}")
        if not summary_parts:
            summary_parts.append(f"Summary recorded ({status}).")
        self._summary_label.setText("\n".join(summary_parts))

        top_recs = recommendations[:3]
        if top_recs:
            self._recs_label.setText("Recommendations:\n" + "\n".join(f"• {r}" for r in top_recs))
            self._recs_label.setVisible(True)
        else:
            self._recs_label.setVisible(False)
