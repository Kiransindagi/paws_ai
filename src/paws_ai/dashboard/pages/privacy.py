"""Privacy, Monitoring, Retention, Diagnostics, and Danger Zone page."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from paws_ai.dashboard.components import CollapsibleCard, SurfaceCard
from paws_ai.storage.retention_settings import (
    DETAIL_MAX_HOURS,
    DETAIL_MIN_HOURS,
    SUMMARY_MAX_DAYS,
    SUMMARY_MIN_DAYS,
)


class PrivacyPage(QScrollArea):
    """Transparent privacy controls, monitoring consent, retention, and diagnostics."""

    save_ai_requested = Signal()
    open_provider_dialog_requested = Signal()
    save_retention_requested = Signal()
    delete_all_requested = Signal()

    def __init__(
        self,
        *,
        detail_retention_hours: float = 24.0,
        summary_retention_days: float = 40.0,
        excluded_processes: tuple[str, ...] = (),
        sensitive_title_terms: tuple[str, ...] = (),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.Shape.NoFrame)

        content = QWidget(self)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 4, 4, 12)
        layout.setSpacing(16)

        # ── Monitoring Consent ──
        mon_card = SurfaceCard(content, padding=20)
        mon_card.add_header(
            "Local Screen Monitoring",
            "Off by default. Requires explicit confirmation before capturing any window.",
        )
        self.priv_monitoring = QCheckBox(
            "Enable local screen monitoring (stays on this device)",
            mon_card,
        )
        self.priv_monitoring_status = QLabel("Monitoring disabled", mon_card)
        self.priv_monitoring_status.setObjectName("bodyText")
        mon_card.body_layout.addWidget(self.priv_monitoring)
        mon_card.body_layout.addWidget(self.priv_monitoring_status)
        layout.addWidget(mon_card)

        # ── AI Provider Controls ──
        ai_card = SurfaceCard(content, padding=20)
        provider_btn = QPushButton("Configure Providers && Keys...", ai_card)
        provider_btn.setObjectName("primaryButton")
        provider_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        provider_btn.clicked.connect(self.open_provider_dialog_requested.emit)
        ai_card.add_header(
            "AI Classification & Providers",
            "Local-only mode is enabled by default. API keys stay in Windows Credential Manager.",
            right_widget=provider_btn,
        )
        self.priv_ai = QCheckBox("Enable AI-assisted classification", ai_card)
        save_ai_row = QHBoxLayout()
        save_ai_btn = QPushButton("Save AI Toggle", ai_card)
        save_ai_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_ai_btn.clicked.connect(self.save_ai_requested.emit)
        self.priv_ai_status = QLabel("", ai_card)
        self.priv_ai_status.setObjectName("bodyText")
        save_ai_row.addWidget(save_ai_btn)
        save_ai_row.addWidget(self.priv_ai_status, 1)
        ai_card.body_layout.addWidget(self.priv_ai)
        ai_card.body_layout.addLayout(save_ai_row)
        layout.addWidget(ai_card)

        # ── Retention & Exclusions ──
        ret_card = SurfaceCard(content, padding=20)
        ret_card.add_header(
            "Data Retention & Exclusions",
            "Observations expire automatically; daily summary aggregates are kept longer.",
        )
        form = QFormLayout()
        self.ret_detail = QDoubleSpinBox(ret_card)
        self.ret_detail.setRange(DETAIL_MIN_HOURS, DETAIL_MAX_HOURS)
        self.ret_detail.setDecimals(1)
        self.ret_detail.setSuffix(" hours")
        self.ret_detail.setValue(detail_retention_hours)
        self.ret_summary = QDoubleSpinBox(ret_card)
        self.ret_summary.setRange(SUMMARY_MIN_DAYS, SUMMARY_MAX_DAYS)
        self.ret_summary.setDecimals(1)
        self.ret_summary.setSuffix(" days")
        self.ret_summary.setValue(summary_retention_days)
        form.addRow("Detail observations", self.ret_detail)
        form.addRow("Daily summaries", self.ret_summary)
        ret_card.body_layout.addLayout(form)

        ret_row = QHBoxLayout()
        save_ret_btn = QPushButton("Save Retention Policy", ret_card)
        save_ret_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_ret_btn.clicked.connect(self.save_retention_requested.emit)
        self.ret_status = QLabel("", ret_card)
        self.ret_status.setObjectName("bodyText")
        ret_row.addWidget(save_ret_btn)
        ret_row.addWidget(self.ret_status, 1)
        ret_card.body_layout.addLayout(ret_row)

        excl_text = ", ".join(excluded_processes) or "built-in defaults (lock screens, vaults)"
        terms_text = ", ".join(sensitive_title_terms) or "built-in defaults (passwords, tokens)"
        excl_label = QLabel(
            f"Excluded processes: {excl_text}\nSensitive title terms: {terms_text}",
            ret_card,
        )
        excl_label.setObjectName("mutedText")
        excl_label.setWordWrap(True)
        ret_card.body_layout.addWidget(excl_label)
        layout.addWidget(ret_card)

        # ── Collapsed Technical Diagnostics Accordion ──
        self.diag_accordion = CollapsibleCard(
            "System && Monitoring Diagnostics",
            content,
            expanded=False,
        )
        self.diag_ocr_worker = QLabel("OCR worker: stopped", self.diag_accordion)
        self.diag_queue = QLabel("Queue depth: 0  •  dropped 0", self.diag_accordion)
        self.diag_ocr_errors = QLabel("OCR errors: 0  •  crashes 0", self.diag_accordion)
        self.diag_ai_runtime = QLabel("AI runtime: not checked", self.diag_accordion)
        for lbl in (
            self.diag_ocr_worker,
            self.diag_queue,
            self.diag_ocr_errors,
            self.diag_ai_runtime,
        ):
            lbl.setObjectName("bodyText")
            lbl.setWordWrap(True)
            self.diag_accordion.content_layout.addWidget(lbl)
        layout.addWidget(self.diag_accordion)

        # ── Danger Zone ──
        danger_card = SurfaceCard(content, padding=20)
        danger_card.add_header(
            "Delete All Local Data",
            "Permanently removes every observation and summary from SQLite. Always asks first.",
        )
        del_row = QHBoxLayout()
        self.delete_button = QPushButton("Delete All Local Data", danger_card)
        self.delete_button.setObjectName("dangerButton")
        self.delete_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.delete_button.clicked.connect(self.delete_all_requested.emit)
        self.priv_status = QLabel("Your activity stays strictly on this device.", danger_card)
        self.priv_status.setObjectName("bodyText")
        del_row.addWidget(self.delete_button)
        del_row.addWidget(self.priv_status, 1)
        danger_card.body_layout.addLayout(del_row)
        layout.addWidget(danger_card)

        layout.addStretch(1)
        self.setWidget(content)
