"""Custom-painted charts for the dashboard with Liquid Glass aesthetic.

The widgets only draw the values they are given. Callers pass real durations
read from SQLite; an empty input renders an explicit empty message instead of
placeholder bars.
"""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

# Color palette matching the dashboard
_PALETTE = (
    "#5E9EFF",  # Blue
    "#00D4E6",  # Cyan
    "#4FD1A5",  # Green
    "#FFB84D",  # Amber
    "#A885FF",  # Violet
    "#FF6B9D",  # Rose
    "#FF9F43",  # Orange
    "#7FD3F0",  # Light Blue
)


def category_color(index: int) -> QColor:
    return QColor(_PALETTE[index % len(_PALETTE)])


_TEXT_PRIMARY = "#F0F4FA"
_TEXT_SECONDARY = "#9AA6B8"
_TEXT_MUTED = "#6B7B94"
_BG_CHART = "rgba(255,255,255,0.02)"
_BORDER_SUBTLE = "rgba(255,255,255,0.06)"


class _ChartBase(QWidget):
    def __init__(self, empty_message: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._empty_message = empty_message
        self.setMinimumHeight(200)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._draw_progress = 1.0  # For entrance animation

    def _paint_empty(self, painter: QPainter, rect: QRectF) -> None:
        painter.setPen(QColor(_TEXT_MUTED))
        font = QFont()
        font.setPointSize(11)
        painter.setFont(font)
        painter.drawText(
            rect,
            Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
            self._empty_message,
        )

    def animate_entrance(self) -> None:
        """Trigger entrance animation."""
        self._draw_progress = 0.0
        self.update()


class CategoryBarChart(_ChartBase):
    """Horizontal bars, one per activity category, scaled to the largest value."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("No category data recorded for this day.", parent)
        self._rows: list[tuple[str, float]] = []

    def set_data(self, category_seconds: dict[str, float]) -> None:
        self._rows = sorted(
            ((name, seconds) for name, seconds in category_seconds.items() if seconds > 0),
            key=lambda item: -item[1],
        )
        self.animate_entrance()

    def rows(self) -> list[tuple[str, float]]:
        return list(self._rows)

    def paintEvent(self, _event) -> None:  # noqa: N802 (Qt override)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = QRectF(self.rect()).adjusted(16, 16, -16, -16)

        if not self._rows:
            self._paint_empty(painter, rect)
            painter.end()
            return

        label_width = 160.0
        value_width = 100.0
        bar_area = max(20.0, rect.width() - label_width - value_width)
        row_height = min(38.0, rect.height() / len(self._rows))
        top_value = self._rows[0][1]

        font = QFont()
        font.setPointSize(11)
        painter.setFont(font)

        # Draw progress for animation
        visible_rows = max(1, int(len(self._rows) * self._draw_progress))

        for index, (name, seconds) in enumerate(self._rows[:visible_rows]):
            y = rect.top() + index * row_height

            # Category name
            painter.setPen(QColor(_TEXT_PRIMARY))
            painter.drawText(
                QRectF(rect.left(), y, label_width - 12, row_height),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                name,
            )

            # Bar with glass gradient
            width = bar_area * (seconds / top_value) if top_value > 0 else 0.0
            bar_rect = QRectF(
                rect.left() + label_width,
                y + row_height * 0.2,
                max(2.0, width * self._draw_progress),
                row_height * 0.6,
            )

            # Glass gradient fill
            gradient = QLinearGradient(bar_rect.topLeft(), bar_rect.topRight())
            color = category_color(index)
            gradient.setColorAt(0, QColor(color))
            gradient.setColorAt(0.5, QColor(color))
            gradient.setColorAt(1, QColor(color.lighter(150)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(gradient)
            painter.drawRoundedRect(bar_rect, 6, 6)

            # Subtle highlight on top
            highlight_rect = QRectF(bar_rect.left(), bar_rect.top(), bar_rect.width(), 2)
            painter.setBrush(QColor(255, 255, 255, 40))
            painter.drawRoundedRect(highlight_rect, 6, 6)

            # Value
            painter.setPen(QColor(_TEXT_SECONDARY))
            painter.drawText(
                QRectF(
                    rect.left() + label_width + bar_area + 8,
                    y,
                    value_width,
                    row_height,
                ),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                _format(seconds),
            )

        painter.end()


class DailyUsageChart(_ChartBase):
    """Vertical bars of active time per stored day, oldest on the left."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("No stored daily summaries yet.", parent)
        self._days: list[tuple[str, float]] = []

    def set_data(self, days: Sequence[tuple[str, float]]) -> None:
        self._days = list(days)
        self.animate_entrance()

    def days(self) -> list[tuple[str, float]]:
        return list(self._days)

    def paintEvent(self, _event) -> None:  # noqa: N802 (Qt override)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = QRectF(self.rect()).adjusted(16, 16, -16, -36)

        if not self._days:
            self._paint_empty(painter, QRectF(self.rect()))
            painter.end()
            return

        top_value = max(seconds for _label, seconds in self._days)
        count = len(self._days)
        slot = rect.width() / count
        bar_width = min(48.0, slot * 0.65)

        font = QFont()
        font.setPointSize(9)
        painter.setFont(font)

        # Baseline
        painter.setPen(QPen(QColor(255, 255, 255, 25), 1))
        painter.drawLine(rect.bottomLeft(), rect.bottomRight())

        visible_bars = max(1, int(count * self._draw_progress))

        for index, (label, seconds) in enumerate(self._days[:visible_bars]):
            x_center = rect.left() + slot * (index + 0.5)
            height = (rect.height() - 20) * (seconds / top_value) if top_value > 0 else 0.0
            animated_height = height * self._draw_progress

            bar_rect = QRectF(
                x_center - bar_width / 2,
                rect.bottom() - animated_height,
                bar_width,
                max(2.0, animated_height),
            )

            # Glass gradient fill
            gradient = QLinearGradient(bar_rect.bottomLeft(), bar_rect.topLeft())
            color = category_color(0)
            gradient.setColorAt(0, QColor(color))
            gradient.setColorAt(0.5, QColor(color))
            gradient.setColorAt(1, QColor(color.lighter(180)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(gradient)
            painter.drawRoundedRect(bar_rect, 6, 6)

            # Top highlight
            highlight_rect = QRectF(bar_rect.left(), bar_rect.top(), bar_rect.width(), 3)
            painter.setBrush(QColor(255, 255, 255, 50))
            painter.drawRoundedRect(highlight_rect, 6, 6)

            # Label
            painter.setPen(QColor(_TEXT_MUTED))
            painter.drawText(
                QRectF(x_center - slot / 2, rect.bottom() + 8, slot, 20),
                Qt.AlignmentFlag.AlignCenter,
                label,
            )

            # Value on hover would go here - for now show on tall bars
            if height > rect.height() * 0.3:
                painter.setPen(QColor(_TEXT_PRIMARY))
                painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
                painter.drawText(
                    QRectF(bar_rect.left(), bar_rect.top() - 18, bar_rect.width(), 16),
                    Qt.AlignmentFlag.AlignCenter,
                    _format(seconds),
                )
                font.setPointSize(9)
                painter.setFont(font)

        painter.end()


class Sparkline(_ChartBase):
    """Compact line sparkline showing a single series of values."""

    def __init__(
        self,
        values: Sequence[float] = (),
        color: str = "#00D4E6",
        width: int = 72,
        height: int = 22,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__("No data.", parent)
        self._values = list(values)
        self._color = color
        self.setFixedSize(width, height)

    def set_data(self, values: Sequence[float]) -> None:
        self._values = list(values)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 (Qt override)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = QRectF(self.rect()).adjusted(2, 2, -2, -2)

        if not self._values:
            painter.end()
            return

        mn = min(self._values)
        mx = max(self._values)
        span = mx - mn
        if span == 0:
            span = 1.0

        n = len(self._values)
        step = rect.width() / max(n - 1, 1)

        path_points = []
        for index, value in enumerate(self._values):
            y = rect.bottom() - (value - mn) / span * rect.height()
            path_points.append((rect.left() + index * step, y))

        pen = QPen(QColor(self._color), 2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        for i in range(len(path_points) - 1):
            x1, y1 = path_points[i]
            x2, y2 = path_points[i + 1]
            painter.drawLine(x1, y1, x2, y2)

        painter.end()


def _format(seconds: float) -> str:
    total = int(max(0.0, seconds))
    hours, remainder = divmod(total, 3600)
    minutes = remainder // 60
    return f"{hours}h {minutes:02d}m" if hours else f"{minutes}m"
