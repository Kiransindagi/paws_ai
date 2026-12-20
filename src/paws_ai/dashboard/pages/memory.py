"""Memory page: stored daily summaries inventory and confirmed per-day deletion."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from paws_ai.dashboard.components import SurfaceCard, format_duration
from paws_ai.dashboard.data import DaySnapshot


class MemoryPage(QScrollArea):
    """Lists persisted daily summaries with explicit per-day deletion."""

    delete_selected_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.Shape.NoFrame)

        content = QWidget(self)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 4, 4, 12)
        layout.setSpacing(16)

        card = SurfaceCard(content, padding=20)
        self.mem_delete_button = QPushButton("Delete Selected Day", card)
        self.mem_delete_button.setObjectName("dangerButton")
        self.mem_delete_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mem_delete_button.clicked.connect(self.delete_selected_requested.emit)
        card.add_header(
            "Stored Daily Summaries",
            "Select a day to remove its observations and summary. Semantic memory is not enabled.",
            right_widget=self.mem_delete_button,
        )

        self.mem_table = QTableWidget(0, 5, card)
        self.mem_table.setHorizontalHeaderLabels(
            ["Date", "Active Time", "Productive", "Idle Time", "Summary Status"]
        )
        self.mem_table.setAlternatingRowColors(True)
        self.mem_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.mem_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.mem_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.mem_table.verticalHeader().setVisible(False)
        self.mem_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.mem_table.setMinimumHeight(320)
        card.body_layout.addWidget(self.mem_table)

        footer = QHBoxLayout()
        self.mem_status = QLabel("Select a day to manage or delete stored records.", card)
        self.mem_status.setObjectName("bodyText")
        self.mem_count_label = QLabel("", card)
        self.mem_count_label.setObjectName("mutedText")
        footer.addWidget(self.mem_status, 1)
        footer.addWidget(self.mem_count_label)
        card.body_layout.addLayout(footer)

        layout.addWidget(card, 1)
        self.setWidget(content)

    def selected_date(self) -> date | None:
        row = self.mem_table.currentRow()
        if row < 0:
            return None
        item = self.mem_table.item(row, 0)
        if item is None:
            return None
        try:
            return date.fromisoformat(item.text().strip())
        except ValueError:
            return None

    def update_view(self, recent_days: list[DaySnapshot], *, detail_count: int) -> None:
        ordered = sorted(recent_days, key=lambda item: item.summary_date, reverse=True)
        self.mem_table.setRowCount(len(ordered))
        for row, day in enumerate(ordered):
            self.mem_table.setItem(row, 0, QTableWidgetItem(day.summary_date.isoformat()))
            self.mem_table.setItem(row, 1, QTableWidgetItem(format_duration(day.active_seconds)))
            self.mem_table.setItem(
                row, 2, QTableWidgetItem(format_duration(day.productive_seconds))
            )
            self.mem_table.setItem(row, 3, QTableWidgetItem(format_duration(day.idle_seconds)))
            self.mem_table.setItem(row, 4, QTableWidgetItem(day.ai_status))
        self.mem_count_label.setText(
            f"{len(ordered)} summary day(s)  •  {detail_count} detail observation(s)"
        )
