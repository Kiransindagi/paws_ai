"""Mini month calendar and daily goals cards matching the editorial reference."""

from __future__ import annotations

import calendar
from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from paws_ai.dashboard.components.cards import SurfaceCard
from paws_ai.dashboard.goals import DailyGoal
from paws_ai.dashboard.themes import LIGHT_THEME, ThemePalette

_WEEKDAYS = ("Mo", "Tu", "We", "Th", "Fr", "Sa", "Su")


class MiniMonthCalendarCard(SurfaceCard):
    """Compact month grid highlighting real monitored dates and selected date."""

    date_selected = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, padding=14)
        self.setMinimumWidth(220)
        self._palette: ThemePalette = LIGHT_THEME
        self._selected: date = date.today()
        self._monitored: set[date] = set()

        header = QHBoxLayout()
        self._month_label = QLabel(self)
        self._month_label.setObjectName("cardTitle")
        self._badge = QLabel(self)
        self._badge.setObjectName("mutedText")
        header.addWidget(self._month_label)
        header.addStretch(1)
        header.addWidget(self._badge)
        self._layout.addLayout(header)

        self._grid = QGridLayout()
        self._grid.setSpacing(3)
        self._layout.addLayout(self._grid)
        self._rebuild()

    def set_state(self, selected: date, monitored_dates: set[date]) -> None:
        self._selected = selected
        self._monitored = set(monitored_dates)
        self._rebuild()

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._rebuild()

    def _clear_grid(self) -> None:
        while self._grid.count():
            item = self._grid.takeAt(0)
            if item is None:
                continue
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

    def _rebuild(self) -> None:
        self._clear_grid()
        year, month = self._selected.year, self._selected.month
        self._month_label.setText(self._selected.strftime("%B %Y"))
        tracked_in_month = sum(
            1 for d in self._monitored if d.year == year and d.month == month
        )
        self._badge.setText(f"{tracked_in_month} tracked")

        for col, name in enumerate(_WEEKDAYS):
            lbl = QLabel(name, self)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet(
                f"color: {self._palette.text_muted}; font-size: 10px; "
                "font-weight: 600; background: transparent; padding-bottom: 4px;"
            )
            self._grid.addWidget(lbl, 0, col)

        cal = calendar.Calendar(firstweekday=0)
        for row_idx, week in enumerate(cal.monthdayscalendar(year, month), start=1):
            for col_idx, day_num in enumerate(week):
                if day_num == 0:
                    continue
                current = date(year, month, day_num)
                btn = QPushButton(str(day_num), self)
                btn.setFixedSize(24, 24)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                is_selected = current == self._selected
                is_monitored = current in self._monitored
                if is_selected:
                    btn.setStyleSheet(
                        f"background-color: {self._palette.accent_primary}; "
                        f"color: {self._palette.accent_primary_text}; border: none; "
                        "border-radius: 12px; font-size: 11px; font-weight: 700; padding: 0px;"
                    )
                elif is_monitored:
                    btn.setStyleSheet(
                        f"background-color: {self._palette.bg_surface_muted}; "
                        f"color: {self._palette.text_primary}; "
                        f"border: 1px solid {self._palette.border_strong}; "
                        "border-radius: 12px; font-size: 11px; font-weight: 600; padding: 0px;"
                    )
                else:
                    btn.setStyleSheet(
                        f"QPushButton {{ background-color: transparent; "
                        f"color: {self._palette.text_muted}; border: none; "
                        "border-radius: 12px; font-size: 11px; padding: 0px; }\n"
                        "QPushButton:hover { "
                        f"background-color: {self._palette.bg_surface_muted}; }}"
                    )
                btn.clicked.connect(lambda _checked=False, d=current: self.date_selected.emit(d))
                self._grid.addWidget(btn, row_idx, col_idx, Qt.AlignmentFlag.AlignCenter)


class DailyGoalsCard(SurfaceCard):
    """Compact daily goals card inspired by the reference's Trip Plan list."""

    goal_added = Signal(str, int)
    goal_toggled = Signal(str)
    goal_removed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, padding=14)
        self._palette: ThemePalette = LIGHT_THEME
        self._counter = QLabel("0 of 0 done", self)
        self._counter.setObjectName("mutedText")
        self.add_header("Daily Plan", "Focus targets & goals", right_widget=self._counter)

        self._rows_host = QWidget(self)
        self._rows_layout = QVBoxLayout(self._rows_host)
        self._rows_layout.setContentsMargins(0, 0, 0, 0)
        self._rows_layout.setSpacing(8)
        self._layout.addWidget(self._rows_host)
        self._layout.addStretch(1)

        add_row = QHBoxLayout()
        add_row.setSpacing(8)
        self._input = QLineEdit(self)
        self._input.setPlaceholderText("Add a daily goal...")
        self._input.returnPressed.connect(self._emit_add)
        self._add_btn = QPushButton("+", self)
        self._add_btn.setObjectName("iconCircleDark")
        self._add_btn.setFixedSize(34, 34)
        self._add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add_btn.setToolTip("Add goal")
        self._add_btn.clicked.connect(self._emit_add)
        add_row.addWidget(self._input, 1)
        add_row.addWidget(self._add_btn)
        self._layout.addLayout(add_row)

        self._goals: list[DailyGoal] = []
        self._rebuild_rows()

    def set_goals(self, goals: list[DailyGoal]) -> None:
        self._goals = list(goals)
        self._rebuild_rows()

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._rebuild_rows()

    def _emit_add(self) -> None:
        text = self._input.text().strip()
        if not text:
            return
        self._input.clear()
        self.goal_added.emit(text, 30)

    def _clear_rows(self) -> None:
        while self._rows_layout.count():
            item = self._rows_layout.takeAt(0)
            if item is None:
                continue
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

    def _rebuild_rows(self) -> None:
        self._clear_rows()
        done_count = sum(1 for goal in self._goals if goal.completed)
        self._counter.setText(f"{done_count} of {len(self._goals)} done")

        if not self._goals:
            empty = QLabel("No goals added for today yet.", self)
            empty.setStyleSheet(
                f"color: {self._palette.text_muted}; font-size: 11px; "
                "padding: 8px 0; background: transparent;"
            )
            self._rows_layout.addWidget(empty)
            return

        for goal in self._goals:
            row_frame = QWidget(self._rows_host)
            row = QHBoxLayout(row_frame)
            row.setContentsMargins(0, 2, 0, 2)
            row.setSpacing(8)

            badge = QLabel("●" if goal.completed else "○", row_frame)
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.setFixedSize(28, 28)
            if goal.completed:
                badge.setStyleSheet(
                    f"background-color: {self._palette.accent_primary}; "
                    f"color: {self._palette.accent_primary_text}; border-radius: 14px; "
                    "font-size: 11px; font-weight: 700;"
                )
            else:
                badge.setStyleSheet(
                    f"background-color: {self._palette.bg_surface_muted}; "
                    f"color: {self._palette.text_primary}; border-radius: 14px; "
                    "font-size: 12px; font-weight: 700;"
                )

            text_col = QVBoxLayout()
            text_col.setSpacing(1)
            title = QLabel(goal.title, row_frame)
            title.setWordWrap(True)
            title.setStyleSheet(
                f"color: {self._palette.text_primary}; font-size: 12px; "
                f"font-weight: 600; background: transparent;"
            )
            meta = QLabel(f"Target: {goal.target_minutes}m", row_frame)
            meta.setStyleSheet(
                f"color: {self._palette.text_muted}; font-size: 10px; background: transparent;"
            )
            text_col.addWidget(title)
            text_col.addWidget(meta)

            toggle = QPushButton("Done" if goal.completed else "Start", row_frame)
            toggle.setCursor(Qt.CursorShape.PointingHandCursor)
            toggle.setFixedHeight(26)
            if goal.completed:
                toggle.setStyleSheet(
                    f"QPushButton {{ background-color: {self._palette.accent_primary}; "
                    f"color: {self._palette.accent_primary_text}; border: none; "
                    "border-radius: 13px; padding: 2px 12px; font-size: 11px; font-weight: 700; }}"
                )
            else:
                toggle.setStyleSheet(
                    f"QPushButton {{ background-color: {self._palette.bg_surface}; "
                    f"color: {self._palette.text_primary}; "
                    f"border: 1px solid {self._palette.border_strong}; "
                    "border-radius: 13px; padding: 2px 12px; font-size: 11px; font-weight: 600; }}"
                )
            toggle.clicked.connect(lambda _checked=False, gid=goal.id: self.goal_toggled.emit(gid))

            remove = QPushButton("×", row_frame)
            remove.setFixedSize(22, 22)
            remove.setToolTip("Remove goal")
            remove.setCursor(Qt.CursorShape.PointingHandCursor)
            remove.setStyleSheet(
                f"QPushButton {{ background: transparent; color: {self._palette.text_muted}; "
                "border: none; font-size: 14px; padding: 0px; }}"
                f"QPushButton:hover {{ color: {self._palette.semantic_unproductive}; }}"
            )
            remove.clicked.connect(lambda _checked=False, gid=goal.id: self.goal_removed.emit(gid))

            row.addWidget(badge)
            row.addLayout(text_col, 1)
            row.addWidget(toggle)
            row.addWidget(remove)
            self._rows_layout.addWidget(row_frame)
