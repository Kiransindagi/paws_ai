"""Privacy, Monitoring, Retention, Diagnostics, and Danger Zone page."""

from __future__ import annotations

from importlib import metadata as importlib_metadata

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from paws_ai.core.paths import branding_logo_path
from paws_ai.dashboard.components import CollapsibleCard, SurfaceCard
from paws_ai.storage.retention_settings import (
    DETAIL_MAX_HOURS,
    DETAIL_MIN_HOURS,
    SUMMARY_MAX_DAYS,
    SUMMARY_MIN_DAYS,
)


def _app_version() -> str:
    try:
        return importlib_metadata.version("paws-ai")
    except importlib_metadata.PackageNotFoundError:
        return "0.2.0.dev0"


class PrivacyPage(QScrollArea):
    """Transparent privacy controls, monitoring consent, retention, and diagnostics."""

    save_ai_requested = Signal()
    open_provider_dialog_requested = Signal()
    save_retention_requested = Signal()
    save_privacy_requested = Signal()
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

        # ── Built-In Screen & Browser Detection ──
        browser_card = SurfaceCard(content, padding=20)
        browser_card.add_header(
            "Built-In Screen & Browser Detection",
            "Runs inside PAWS AI — no browser extension required. Exclusions apply locally.",
        )
        self.priv_browser_uia = QCheckBox(
            "Detect active browser website via built-in Windows UI Automation",
            browser_card,
        )
        self.priv_browser_uia.setChecked(True)
        self.priv_browser_status = QLabel(
            "Built-in detection: Windows API + UI Automation + local OCR",
            browser_card,
        )
        self.priv_browser_status.setObjectName("mutedText")
        excl_form = QFormLayout()
        self.excl_apps_input = QLineEdit(browser_card)
        self.excl_apps_input.setPlaceholderText("e.g. keepassxc.exe, banking_app.exe")
        self.excl_domains_input = QLineEdit(browser_card)
        self.excl_domains_input.setPlaceholderText("e.g. bank.example.com, private.example.org")
        excl_form.addRow("Excluded apps", self.excl_apps_input)
        excl_form.addRow("Excluded domains", self.excl_domains_input)
        save_priv_row = QHBoxLayout()
        save_priv_btn = QPushButton("Save Privacy Controls", browser_card)
        save_priv_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_priv_btn.clicked.connect(self.save_privacy_requested.emit)
        self.excl_status = QLabel("", browser_card)
        self.excl_status.setObjectName("bodyText")
        save_priv_row.addWidget(save_priv_btn)
        save_priv_row.addWidget(self.excl_status, 1)
        browser_card.body_layout.addWidget(self.priv_browser_uia)
        browser_card.body_layout.addWidget(self.priv_browser_status)
        browser_card.body_layout.addLayout(excl_form)
        browser_card.body_layout.addLayout(save_priv_row)
        layout.addWidget(browser_card)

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

        # ── About PAWS AI ──
        about_card = SurfaceCard(content, padding=18)
        about_row = QHBoxLayout()
        about_row.setSpacing(14)
        about_logo = QLabel(about_card)
        about_logo.setFixedSize(52, 52)
        about_logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_path = branding_logo_path()
        about_pix = QPixmap(str(logo_path)) if logo_path.is_file() else QPixmap()
        if not about_pix.isNull():
            about_logo.setPixmap(
                about_pix.scaled(
                    44,
                    44,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
            about_logo.setStyleSheet(
                "background-color: #000000; border-radius: 12px; "
                "border: 1px solid #2A2E35; padding: 3px;"
            )
        else:
            about_logo.setObjectName("brandMark")
            about_logo.setText("P")

        about_col = QVBoxLayout()
        about_col.setSpacing(2)
        about_title = QLabel(f"PAWS AI  •  v{_app_version()}", about_card)
        about_title.setObjectName("cardTitle")
        about_desc = QLabel(
            "Local-first Windows desktop companion combining a 3D pet, opt-in activity "
            "monitoring, privacy-filtered analytics, AI providers, and optional semantic memory.",
            about_card,
        )
        about_desc.setObjectName("bodyText")
        about_desc.setWordWrap(True)
        about_repo = QLabel("Source: https://github.com/Kiransindagi/paws_ai", about_card)
        about_repo.setObjectName("mutedText")
        about_col.addWidget(about_title)
        about_col.addWidget(about_desc)
        about_col.addWidget(about_repo)
        about_row.addWidget(about_logo, 0, Qt.AlignmentFlag.AlignTop)
        about_row.addLayout(about_col, 1)
        about_card.body_layout.addLayout(about_row)
        layout.addWidget(about_card)

        layout.addStretch(1)
        self.setWidget(content)
