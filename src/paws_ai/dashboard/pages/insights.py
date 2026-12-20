"""AI Insights page: provider status, grounded insights, and stored AI summary list."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from paws_ai.dashboard.components import BasisTag, SurfaceCard
from paws_ai.dashboard.data import DashboardInsight, DaySnapshot
from paws_ai.dashboard.themes import LIGHT_THEME, ThemePalette
from paws_ai.intelligence.coaching import CoachItem, CoachReport

_RECOMMENDATION_LABELS = (
    ("achievements", "Achievement"),
    ("potential_distractions", "Distraction"),
    ("productivity_patterns", "Pattern"),
    ("improvement_suggestions", "Suggestion"),
    ("priorities_for_tomorrow", "Tomorrow"),
)


class InsightsPage(QScrollArea):
    """Displays provider health, attributed insights, and persisted AI summaries."""

    open_settings_requested = Signal()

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

        status_card = SurfaceCard(content, padding=18)
        settings_btn = QPushButton("Configure Providers", status_card)
        settings_btn.setObjectName("primaryButton")
        settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        settings_btn.clicked.connect(self.open_settings_requested.emit)
        status_card.add_header(
            "AI Provider Status",
            "PAWS AI works fully with deterministic analytics even without an LLM.",
            right_widget=settings_btn,
        )
        badge_row = QHBoxLayout()
        self.ai_status_badge = QLabel("Unavailable", status_card)
        self.ai_status_badge.setObjectName("statusBadge")
        badge_row.addWidget(self.ai_status_badge)
        badge_row.addStretch(1)
        status_card.body_layout.addLayout(badge_row)

        self.ai_inference_status = QLabel(
            "Inference status: not checked yet.",
            status_card,
        )
        self.ai_inference_status.setObjectName("bodyText")
        self.ai_inference_status.setWordWrap(True)
        status_card.body_layout.addWidget(self.ai_inference_status)

        self.ai_banner_label = QLabel("", status_card)
        self.ai_banner_label.setObjectName("aiBannerLabel")
        self.ai_banner_label.setWordWrap(True)
        self.ai_banner_label.hide()
        status_card.body_layout.addWidget(self.ai_banner_label)
        layout.addWidget(status_card)

        self._grounded_card = SurfaceCard(content, padding=18)
        self._grounded_card.add_header(
            "AI Coach & Grounded Insights",
            "Every recommendation is labeled with its data basis and concise evidence.",
        )
        self._grounded_host = QWidget(self._grounded_card)
        self._grounded_layout = QVBoxLayout(self._grounded_host)
        self._grounded_layout.setContentsMargins(0, 0, 0, 0)
        self._grounded_layout.setSpacing(10)
        self._grounded_card.body_layout.addWidget(self._grounded_host)
        layout.addWidget(self._grounded_card)

        summary_card = SurfaceCard(content, padding=18)
        summary_card.add_header(
            "Stored Daily Summary & Recommendations",
            "Only aggregate durations are sent to AI providers — never screenshots or OCR text.",
        )
        self.ai_list = QListWidget(summary_card)
        self.ai_list.setObjectName("aiList")
        self.ai_list.setMinimumHeight(240)
        self.ai_list.setWordWrap(True)
        summary_card.body_layout.addWidget(self.ai_list)
        layout.addWidget(summary_card, 1)

        self.setWidget(content)

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        if self.ai_banner_label.text().strip():
            self._style_banner(self.ai_banner_label.text())

    def _style_banner(self, message: str) -> None:
        is_restored = "restored" in message.lower()
        if is_restored:
            bg = "#14532D" if self._palette.name == "dark" else "#DCFCE7"
            fg = "#DCFCE7" if self._palette.name == "dark" else "#166534"
            border = "#22C55E"
        else:
            bg = "#451A03" if self._palette.name == "dark" else "#FEF3C7"
            fg = "#FEF3C7" if self._palette.name == "dark" else "#92400E"
            border = "#D97706"
        self.ai_banner_label.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border: 1px solid {border}; "
            "border-radius: 10px; padding: 8px 12px; font-size: 12px; font-weight: 600;"
        )

    def update_provider_status(
        self,
        *,
        badge_text: str,
        inference_text: str,
        banner_message: str = "",
    ) -> None:
        self.ai_status_badge.setText(badge_text)
        self.ai_inference_status.setText(inference_text)
        cleaned = banner_message.strip()
        if not cleaned:
            self.ai_banner_label.clear()
            self.ai_banner_label.hide()
        else:
            self.ai_banner_label.setText(cleaned)
            self._style_banner(cleaned)
            self.ai_banner_label.show()

    def _add_coach_item_card(self, item: CoachItem) -> None:
        card = QFrame(self._grounded_host)
        card.setObjectName("mutedCard")
        row = QHBoxLayout(card)
        row.setContentsMargins(14, 10, 14, 10)
        row.setSpacing(12)
        row.addWidget(BasisTag(item.basis, card), 0, Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(2)
        text = QLabel(item.text, card)
        text.setWordWrap(True)
        text.setStyleSheet("font-size: 13px; font-weight: 600; background: transparent;")
        col.addWidget(text)
        if item.evidence_ref:
            ev = QLabel(item.evidence_ref, card)
            ev.setWordWrap(True)
            ev.setStyleSheet(
                f"font-size: 11px; color: {self._palette.text_muted}; background: transparent;"
            )
            col.addWidget(ev)
        row.addLayout(col, 1)
        self._grounded_layout.addWidget(card)

    def update_view(
        self,
        *,
        day_snapshot: DaySnapshot | None,
        insights: list[DashboardInsight],
        coach_report: CoachReport | None = None,
    ) -> None:
        while self._grounded_layout.count():
            item = self._grounded_layout.takeAt(0)
            if item is None:
                continue
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

        if coach_report is not None and coach_report.has_data:
            if coach_report.daily_summary:
                summary_box = QFrame(self._grounded_host)
                summary_box.setObjectName("mutedCard")
                scol = QVBoxLayout(summary_box)
                scol.setContentsMargins(14, 12, 14, 12)
                scol.setSpacing(4)
                stitle = QLabel("Daily Summary", summary_box)
                stitle.setStyleSheet(
                    f"font-size: 11px; font-weight: 700; color: {self._palette.text_muted}; "
                    "background: transparent;"
                )
                stext = QLabel(coach_report.daily_summary, summary_box)
                stext.setWordWrap(True)
                stext.setStyleSheet("font-size: 13px; font-weight: 600; background: transparent;")
                scol.addWidget(stitle)
                scol.addWidget(stext)
                self._grounded_layout.addWidget(summary_box)

            sections = (
                ("Key Observations", coach_report.key_observations),
                ("Areas for Improvement", coach_report.areas_for_improvement),
                ("Focus Recommendations", coach_report.focus_recommendations),
                ("Learning Recommendations", coach_report.learning_recommendations),
                ("Suggested Next Actions", coach_report.suggested_next_actions),
            )
            for heading, items in sections:
                if not items:
                    continue
                sec_lbl = QLabel(heading, self._grounded_host)
                sec_lbl.setStyleSheet(
                    f"font-size: 12px; font-weight: 700; color: {self._palette.text_muted}; "
                    "padding-top: 6px; background: transparent;"
                )
                self._grounded_layout.addWidget(sec_lbl)
                for coach_item in items:
                    self._add_coach_item_card(coach_item)
        elif not insights:
            empty = QLabel(
                "No insights available for this date yet. Record activity to unlock "
                "measured and deterministic observations.",
                self._grounded_host,
            )
            empty.setWordWrap(True)
            empty.setStyleSheet(
                f"font-size: 12px; color: {self._palette.text_muted}; background: transparent;"
            )
            self._grounded_layout.addWidget(empty)
        else:
            for insight in insights:
                card = QFrame(self._grounded_host)
                card.setObjectName("mutedCard")
                row = QHBoxLayout(card)
                row.setContentsMargins(14, 12, 14, 12)
                row.setSpacing(12)
                row.addWidget(BasisTag(insight.basis, card), 0, Qt.AlignmentFlag.AlignTop)
                col = QVBoxLayout()
                col.setSpacing(2)
                title = QLabel(insight.title, card)
                title.setWordWrap(True)
                title.setStyleSheet("font-size: 13px; font-weight: 600; background: transparent;")
                detail = QLabel(insight.detail, card)
                detail.setWordWrap(True)
                detail.setStyleSheet(
                    f"font-size: 11px; color: {self._palette.text_muted}; background: transparent;"
                )
                col.addWidget(title)
                col.addWidget(detail)
                row.addLayout(col, 1)
                self._grounded_layout.addWidget(card)

        self.ai_list.clear()
        if day_snapshot is None:
            self.ai_list.addItem("No daily summary stored for this date yet.")
            return

        model_info = f" ({day_snapshot.model_name})" if day_snapshot.model_name else ""
        self.ai_list.addItem(f"Summary status: {day_snapshot.ai_status}{model_info}")
        added_rec = False
        for key, label in _RECOMMENDATION_LABELS:
            for text in day_snapshot.recommendations.get(key, []):
                self.ai_list.addItem(f"{label}: {text}")
                added_rec = True
        if not added_rec:
            self.ai_list.addItem(
                "No AI recommendations stored for this day. "
                "Deterministic analytics remain available."
            )
