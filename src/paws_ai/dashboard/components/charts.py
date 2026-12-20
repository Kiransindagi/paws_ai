"""Custom-painted editorial charts styled after capsule-pill reference visuals."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPaintEvent, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from paws_ai.dashboard.data import SevenDayPoint
from paws_ai.dashboard.themes import LIGHT_THEME, ThemePalette

_PALETTE = (
    "#111214",
    "#15803D",
    "#4B5563",
    "#D97706",
    "#64748B",
    "#94A3B8",
    "#DC2626",
    "#334155",
)


def category_color(index: int) -> QColor:
    return QColor(_PALETTE[index % len(_PALETTE)])


def _format(seconds: float) -> str:
    total = int(max(0.0, seconds))
    hours, remainder = divmod(total, 3600)
    minutes = remainder // 60
    return f"{hours}h {minutes:02d}m" if hours else f"{minutes}m"


def _format_compact(seconds: float) -> str:
    total = int(max(0.0, seconds))
    if total >= 3600:
        return f"{total / 3600.0:.1f}h"
    return f"{total // 60}m"


class _ChartBase(QWidget):
    def __init__(self, empty_message: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._empty_message = empty_message
        self._palette: ThemePalette = LIGHT_THEME
        self.setMinimumHeight(180)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def _paint_empty(self, painter: QPainter, rect: QRectF) -> None:
        painter.setPen(QColor(self._palette.text_muted))
        painter.setFont(QFont("Segoe UI", 10))
        painter.drawText(
            rect,
            Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
            self._empty_message,
        )


class PillBarTrendChart(_ChartBase):
    """7-day rounded capsule-pill bar chart with explicit missing-data markers."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("No daily activity recorded in the last 7 days.", parent)
        self._points: list[SevenDayPoint] = []
        self.setMinimumHeight(190)

    def set_points(self, points: Sequence[SevenDayPoint]) -> None:
        self._points = list(points)
        self.update()

    def points(self) -> list[SevenDayPoint]:
        return list(self._points)

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(8, 22, -8, -28)

        populated = [pt for pt in self._points if pt.has_data and pt.total_seconds > 0.0]
        if not self._points or not populated:
            self._paint_empty(painter, QRectF(self.rect()).adjusted(12, 12, -12, -12))
            painter.end()
            return

        top_value = max(pt.total_seconds for pt in populated)
        peak_index = max(
            range(len(self._points)),
            key=lambda idx: self._points[idx].total_seconds if self._points[idx].has_data else -1.0,
        )
        slot = rect.width() / len(self._points)
        bar_width = min(34.0, max(18.0, slot * 0.56))
        radius = bar_width / 2.0

        for idx, pt in enumerate(self._points):
            cx = rect.left() + slot * (idx + 0.5)
            bar_x = cx - bar_width / 2.0

            if not pt.has_data or pt.total_seconds <= 0.0:
                # Subtle dashed capsule indicates missing data — never invents a bar.
                placeholder_h = min(28.0, rect.height() * 0.22)
                placeholder_rect = QRectF(
                    bar_x, rect.bottom() - placeholder_h, bar_width, placeholder_h
                )
                pen = QPen(QColor(self._palette.border_strong), 1, Qt.PenStyle.DashLine)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(placeholder_rect, radius, radius)

                painter.setPen(QColor(self._palette.text_muted))
                painter.setFont(QFont("Segoe UI", 8))
                painter.drawText(
                    QRectF(cx - slot / 2.0, placeholder_rect.top() - 16, slot, 14),
                    Qt.AlignmentFlag.AlignCenter,
                    "—",
                )
            else:
                ratio = pt.total_seconds / top_value if top_value > 0 else 0.0
                height = max(24.0, (rect.height() - 6.0) * ratio)
                bar_rect = QRectF(bar_x, rect.bottom() - height, bar_width, height)

                is_peak = idx == peak_index
                fill = QColor(self._palette.bar_active if is_peak else self._palette.bar_inactive)
                bar_path = QPainterPath()
                bar_path.addRoundedRect(bar_rect, radius, radius)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(fill)
                painter.drawPath(bar_path)

                # Inner accent marker clipped cleanly inside the capsule silhouette.
                if pt.unproductive_seconds > 0.0:
                    unprod_h = max(8.0, height * (pt.unproductive_seconds / pt.total_seconds))
                    unprod_rect = QRectF(bar_x, bar_rect.top(), bar_width, min(height, unprod_h))
                    painter.save()
                    painter.setClipPath(bar_path)
                    painter.setBrush(QColor(self._palette.bar_unproductive))
                    painter.drawRect(unprod_rect)
                    painter.restore()

                val_color = (
                    self._palette.text_primary if is_peak else self._palette.text_secondary
                )
                val_weight = QFont.Weight.Bold if is_peak else QFont.Weight.Normal
                val_text = (
                    _format_compact(pt.total_seconds)
                    if slot < 44.0
                    else _format(pt.total_seconds)
                )
                val_font_size = 7 if slot < 44.0 else 8
                painter.setPen(QColor(val_color))
                painter.setFont(QFont("Segoe UI", val_font_size, val_weight))
                painter.drawText(
                    QRectF(cx - slot / 2.0, bar_rect.top() - 18, slot, 16),
                    Qt.AlignmentFlag.AlignCenter,
                    val_text,
                )

            lbl_color = (
                self._palette.text_primary if idx == peak_index else self._palette.text_muted
            )
            lbl_weight = QFont.Weight.DemiBold if idx == peak_index else QFont.Weight.Normal
            painter.setPen(QColor(lbl_color))
            painter.setFont(QFont("Segoe UI", 9, lbl_weight))
            painter.drawText(
                QRectF(cx - slot / 2.0, rect.bottom() + 8, slot, 18),
                Qt.AlignmentFlag.AlignCenter,
                pt.label,
            )

        painter.end()


class CategoryBarChart(_ChartBase):
    """Horizontal bars, one per activity category, scaled to the largest value."""

    def __init__(self, parent: QWidget | None = None, *, compact: bool = False) -> None:
        super().__init__("No category data recorded for this day.", parent)
        self._rows: list[tuple[str, float]] = []
        self._compact = compact

    def set_data(self, category_seconds: dict[str, float]) -> None:
        self._rows = sorted(
            ((name, seconds) for name, seconds in category_seconds.items() if seconds > 0),
            key=lambda item: -item[1],
        )
        self.update()

    def rows(self) -> list[tuple[str, float]]:
        return list(self._rows)

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(8, 10, -8, -10)

        if not self._rows:
            self._paint_empty(painter, rect)
            painter.end()
            return

        top_value = self._rows[0][1]

        if self._compact:
            row_height = min(40.0, max(30.0, rect.height() / len(self._rows)))
            for index, (name, seconds) in enumerate(self._rows):
                y = rect.top() + index * row_height
                if y + row_height > rect.bottom() + 4:
                    break
                painter.setPen(QColor(self._palette.text_primary))
                row_weight = QFont.Weight.DemiBold if index == 0 else QFont.Weight.Normal
                painter.setFont(QFont("Segoe UI", 9, row_weight))
                painter.drawText(
                    QRectF(rect.left(), y, rect.width() - 62, 16),
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                    name.replace("_", " ").title(),
                )
                painter.setPen(QColor(self._palette.text_secondary))
                painter.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
                painter.drawText(
                    QRectF(rect.right() - 62, y, 62, 16),
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                    _format(seconds),
                )
                track_rect = QRectF(rect.left(), y + 20, rect.width(), 8.0)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(self._palette.bar_inactive))
                painter.drawRoundedRect(track_rect, 4.0, 4.0)
                width = track_rect.width() * (seconds / top_value) if top_value > 0 else 0.0
                fill_rect = QRectF(track_rect.left(), track_rect.top(), max(8.0, width), 8.0)
                compact_color = (
                    self._palette.bar_active if index == 0 else self._palette.semantic_neutral
                )
                painter.setBrush(QColor(compact_color))
                painter.drawRoundedRect(fill_rect, 4.0, 4.0)
            painter.end()
            return

        label_width = min(130.0, rect.width() * 0.34)
        value_width = 68.0
        bar_area = max(30.0, rect.width() - label_width - value_width - 12.0)
        row_height = min(36.0, max(26.0, rect.height() / len(self._rows)))

        for index, (name, seconds) in enumerate(self._rows):
            y = rect.top() + index * row_height
            if y + row_height > rect.bottom() + 4:
                break

            painter.setPen(QColor(self._palette.text_primary))
            cat_weight = QFont.Weight.DemiBold if index == 0 else QFont.Weight.Normal
            painter.setFont(QFont("Segoe UI", 10, cat_weight))
            painter.drawText(
                QRectF(rect.left(), y, label_width - 8, row_height),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                name.replace("_", " ").title(),
            )

            track_rect = QRectF(
                rect.left() + label_width,
                y + row_height * 0.30,
                bar_area,
                row_height * 0.40,
            )
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(self._palette.bar_inactive))
            track_r = track_rect.height() / 2.0
            painter.drawRoundedRect(track_rect, track_r, track_r)

            width = bar_area * (seconds / top_value) if top_value > 0 else 0.0
            fill_rect = QRectF(
                track_rect.left(),
                track_rect.top(),
                max(track_rect.height(), width),
                track_rect.height(),
            )
            bar_hex = self._palette.bar_active if index == 0 else self._palette.semantic_neutral
            bar_color = QColor(bar_hex)
            painter.setBrush(bar_color)
            painter.drawRoundedRect(fill_rect, fill_rect.height() / 2.0, fill_rect.height() / 2.0)

            painter.setPen(QColor(self._palette.text_secondary))
            painter.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
            painter.drawText(
                QRectF(rect.left() + label_width + bar_area + 8, y, value_width, row_height),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                _format(seconds),
            )

        painter.end()


class DailyUsageChart(_ChartBase):
    """Vertical capsule-pill bars of active time per stored day, oldest on the left."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("No stored daily summaries yet.", parent)
        self._days: list[tuple[str, float]] = []

    def set_data(self, days: Sequence[tuple[str, float]]) -> None:
        self._days = list(days)
        self.update()

    def days(self) -> list[tuple[str, float]]:
        return list(self._days)

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(12, 22, -12, -28)

        if not self._days:
            self._paint_empty(painter, QRectF(self.rect()))
            painter.end()
            return

        top_value = max(seconds for _label, seconds in self._days)
        peak_idx = max(range(len(self._days)), key=lambda i: self._days[i][1])
        slot = rect.width() / len(self._days)
        bar_width = min(38.0, max(16.0, slot * 0.56))
        radius = bar_width / 2.0

        for index, (label, seconds) in enumerate(self._days):
            cx = rect.left() + slot * (index + 0.5)
            height = (
                max(16.0, (rect.height() - 6.0) * (seconds / top_value))
                if top_value > 0
                else 16.0
            )
            bar_rect = QRectF(cx - bar_width / 2.0, rect.bottom() - height, bar_width, height)

            is_peak = index == peak_idx
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(
                QColor(self._palette.bar_active if is_peak else self._palette.bar_inactive)
            )
            painter.drawRoundedRect(bar_rect, radius, radius)

            painter.setPen(QColor(self._palette.text_secondary))
            day_weight = QFont.Weight.Bold if is_peak else QFont.Weight.Normal
            val_text = _format_compact(seconds) if slot < 44.0 else _format(seconds)
            val_font_size = 7 if slot < 44.0 else 8
            painter.setFont(QFont("Segoe UI", val_font_size, day_weight))
            painter.drawText(
                QRectF(cx - slot / 2.0, bar_rect.top() - 18, slot, 16),
                Qt.AlignmentFlag.AlignCenter,
                val_text,
            )
            painter.setPen(QColor(self._palette.text_muted))
            painter.setFont(QFont("Segoe UI", 9))
            painter.drawText(
                QRectF(cx - slot / 2.0, rect.bottom() + 8, slot, 18),
                Qt.AlignmentFlag.AlignCenter,
                label,
            )

        painter.end()


class Sparkline(_ChartBase):
    """Compact line sparkline showing a single series of values."""

    def __init__(
        self,
        values: Sequence[float] = (),
        color: str = "#111214",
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

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        if not self._values:
            painter.end()
            return
        mn = min(self._values)
        mx = max(self._values)
        span = (mx - mn) or 1.0
        step = rect.width() / max(len(self._values) - 1, 1)
        pts = [
            (rect.left() + idx * step, rect.bottom() - (val - mn) / span * rect.height())
            for idx, val in enumerate(self._values)
        ]
        pen = QPen(QColor(self._color), 2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        for idx in range(len(pts) - 1):
            painter.drawLine(
                QPointF(pts[idx][0], pts[idx][1]),
                QPointF(pts[idx + 1][0], pts[idx + 1][1]),
            )
        painter.end()
