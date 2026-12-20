"""Memory page: daily summaries inventory and opt-in semantic memory controls."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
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

if TYPE_CHECKING:
    from paws_ai.intelligence.memory.models import MemoryRecord, MemoryStatus


class MemoryPage(QScrollArea):
    """Lists persisted daily summaries and opt-in semantic memory records."""

    delete_selected_requested = Signal()
    semantic_memory_toggled = Signal(bool)
    delete_memory_requested = Signal(str)
    clear_memories_requested = Signal()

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
            "Select a day to remove its observations, summary, and linked memories.",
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
        self.mem_table.setMinimumHeight(260)
        card.body_layout.addWidget(self.mem_table)

        footer = QHBoxLayout()
        self.mem_status = QLabel("Select a day to manage or delete stored records.", card)
        self.mem_status.setObjectName("bodyText")
        self.mem_count_label = QLabel("", card)
        self.mem_count_label.setObjectName("mutedText")
        footer.addWidget(self.mem_status, 1)
        footer.addWidget(self.mem_count_label)
        card.body_layout.addLayout(footer)
        layout.addWidget(card)

        # Opt-in Semantic Memory section
        sem_card = SurfaceCard(content, padding=20)
        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.sem_delete_btn = QPushButton("Delete Selected Memory", sem_card)
        self.sem_delete_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sem_delete_btn.clicked.connect(self._emit_delete_memory)
        self.sem_clear_btn = QPushButton("Clear All Memories", sem_card)
        self.sem_clear_btn.setObjectName("dangerButton")
        self.sem_clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sem_clear_btn.clicked.connect(self.clear_memories_requested.emit)
        actions_host = QWidget(sem_card)
        actions_host.setLayout(actions)
        actions.setContentsMargins(0, 0, 0, 0)
        actions.addWidget(self.sem_delete_btn)
        actions.addWidget(self.sem_clear_btn)
        sem_card.add_header(
            "Semantic Memory (Opt-In)",
            "Stores derived summaries and compact local vectors only — never OCR or screenshots.",
            right_widget=actions_host,
        )

        self.sem_enabled_checkbox = QCheckBox("Enable local semantic memory (opt-in)", sem_card)
        self.sem_enabled_checkbox.toggled.connect(self.semantic_memory_toggled.emit)
        sem_card.body_layout.addWidget(self.sem_enabled_checkbox)

        meta_row = QHBoxLayout()
        self.sem_status_label = QLabel("Semantic memory is disabled (0 stored).", sem_card)
        self.sem_status_label.setObjectName("bodyText")
        self.sem_provider_label = QLabel("Embedding provider: none", sem_card)
        self.sem_provider_label.setObjectName("mutedText")
        meta_row.addWidget(self.sem_status_label, 1)
        meta_row.addWidget(self.sem_provider_label)
        sem_card.body_layout.addLayout(meta_row)

        self.sem_table = QTableWidget(0, 4, sem_card)
        self.sem_table.setHorizontalHeaderLabels(
            ["Date", "Type", "Derived Summary", "Provider / Model"]
        )
        self.sem_table.setAlternatingRowColors(True)
        self.sem_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.sem_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.sem_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.sem_table.verticalHeader().setVisible(False)
        hdr = self.sem_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.sem_table.setMinimumHeight(220)
        sem_card.body_layout.addWidget(self.sem_table)

        self.sem_action_status = QLabel("", sem_card)
        self.sem_action_status.setObjectName("mutedText")
        sem_card.body_layout.addWidget(self.sem_action_status)

        layout.addWidget(sem_card, 1)
        self.setWidget(content)

    def _emit_delete_memory(self) -> None:
        memory_id = self.selected_memory_id()
        if not memory_id:
            self.sem_action_status.setText("Select a semantic memory row first.")
            return
        self.delete_memory_requested.emit(memory_id)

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

    def selected_memory_id(self) -> str | None:
        row = self.sem_table.currentRow()
        if row < 0:
            return None
        item = self.sem_table.item(row, 0)
        if item is None:
            return None
        raw = item.data(Qt.ItemDataRole.UserRole)
        return str(raw) if raw else None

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

    def update_semantic_memory(
        self,
        status: MemoryStatus | None,
        records: Sequence[MemoryRecord],
    ) -> None:
        if status is None:
            self.sem_enabled_checkbox.blockSignals(True)
            self.sem_enabled_checkbox.setChecked(False)
            self.sem_enabled_checkbox.blockSignals(False)
            self.sem_status_label.setText("Semantic memory unavailable in this session.")
            self.sem_provider_label.setText("Embedding provider: none")
            self.sem_table.setRowCount(0)
            return

        self.sem_enabled_checkbox.blockSignals(True)
        self.sem_enabled_checkbox.setChecked(status.enabled)
        self.sem_enabled_checkbox.blockSignals(False)

        state = "Enabled" if status.enabled else "Disabled"
        size_kb = status.storage_bytes / 1024.0
        extra = f"  •  {status.last_error}" if status.last_error else ""
        self.sem_status_label.setText(
            f"{state}  •  {status.total_memories} memory(ies) "
            f"({status.embedded_memories} embedded, {size_kb:.1f} KB){extra}"
        )
        if status.provider_id and status.embedding_model:
            mode = "vector + keyword" if status.embeddings_available else "keyword fallback"
            self.sem_provider_label.setText(
                f"Embeddings: {status.provider_id}/{status.embedding_model} ({mode})"
            )
        else:
            self.sem_provider_label.setText("Embeddings: keyword fallback (no model configured)")

        self.sem_table.setRowCount(len(records))
        for row, record in enumerate(records):
            date_item = QTableWidgetItem(record.memory_date.isoformat())
            date_item.setData(Qt.ItemDataRole.UserRole, record.memory_id)
            type_item = QTableWidgetItem(record.memory_type.replace("_", " "))
            abstract_item = QTableWidgetItem(record.abstract)
            abstract_item.setToolTip(record.abstract)
            source = (
                f"{record.provider_id}/{record.embedding_model}"
                if record.provider_id and record.embedding_model
                else "keyword only"
            )
            source_item = QTableWidgetItem(source)
            self.sem_table.setItem(row, 0, date_item)
            self.sem_table.setItem(row, 1, type_item)
            self.sem_table.setItem(row, 2, abstract_item)
            self.sem_table.setItem(row, 3, source_item)
