"""Reusable editorial dashboard cards, status pills, and basis badges."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from paws_ai.dashboard.data import FocusSessionState, InsightBasis
from paws_ai.dashboard.themes import LIGHT_THEME, ThemePalette
from paws_ai.monitoring.browser.models import site_display_name

_CATEGORY_BADGES: dict[str, str] = {
    "coding": "CODING",
    "debugging": "DEBUG",
    "learning": "LEARNING",
    "research": "RESEARCH",
    "reading": "READING",
    "writing": "WRITING",
    "communication": "COMMS",
    "meetings": "MEETINGS",
    "social media": "SOCIAL",
    "entertainment": "MEDIA",
    "browsing": "BROWSING",
    "administration": "ADMIN",
    "design": "DESIGN",
    "data analysis": "DATA",
    "job search": "JOBS",
    "idle": "IDLE",
    "unknown": "UNKNOWN",
}

_APP_BADGES: dict[str, str] = {
    "microsoft edge": "EDGE",
    "google chrome": "CHROME",
    "mozilla firefox": "FIREFOX",
    "brave": "BRAVE",
    "opera": "OPERA",
    "vivaldi": "VIVALDI",
    "visual studio code": "VS CODE",
    "antigravity ide": "IDE",
    "windows terminal": "TERMINAL",
    "powershell": "SHELL",
    "command prompt": "CMD",
    "paws ai": "PAWS AI",
    "file explorer": "FILES",
}

_BROWSER_APP_KEYS = frozenset(
    {
        "microsoft edge",
        "google chrome",
        "mozilla firefox",
        "brave",
        "arc",
        "opera",
        "vivaldi",
        "chromium",
        "msedge",
        "chrome",
        "firefox",
    }
)


def _format_site_or_app(
    app_name: str,
    current_website: str,
    current_activity: str,
) -> tuple[str, str]:
    """Return ``(badge, full_label)`` with proper spelling — never chopped mid-word."""
    base_name = app_name.removesuffix(".exe").strip()
    lower_name = base_name.casefold()

    site_name = ""
    if current_website:
        site_name = site_display_name(current_website)
    if not site_name and " — " in current_activity:
        candidate = current_activity.split(" — ", 1)[0].strip()
        if candidate and candidate.casefold() != lower_name:
            site_name = candidate

    if lower_name in _BROWSER_APP_KEYS and site_name:
        return site_name.upper(), f"{site_name} ({base_name})"

    if lower_name in _APP_BADGES:
        return _APP_BADGES[lower_name], base_name

    if "terminal" in lower_name:
        return "TERMINAL", base_name

    first_word = base_name.split()[0] if base_name.split() else "APP"
    return (first_word.upper() if len(first_word) <= 12 else f"{first_word[:11].upper()}…"), (
        base_name
    )


def _format_category_badge(category_label: str) -> str:
    cleaned = (category_label or "").strip()
    if not cleaned:
        return "UNKNOWN"
    mapped = _CATEGORY_BADGES.get(cleaned.casefold())
    if mapped:
        return mapped
    return cleaned.upper() if len(cleaned) <= 12 else cleaned.split()[0].upper()


def _fmt_duration(seconds: float) -> str:
    total = int(max(0.0, seconds))
    hours, remainder = divmod(total, 3600)
    minutes = remainder // 60
    return f"{hours}h {minutes:02d}m" if hours else f"{minutes}m"


class SurfaceCard(QFrame):
    """Elevated rounded white card with subtle 1px border."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        padding: int = 20,
        object_name: str = "surfaceCard",
    ) -> None:
        super().__init__(parent)
        self.setObjectName(object_name)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(padding, padding, padding, padding)
        self._layout.setSpacing(12)

    @property
    def body_layout(self) -> QVBoxLayout:
        return self._layout

    def add_header(
        self,
        title: str,
        subtitle: str = "",
        *,
        right_widget: QWidget | None = None,
    ) -> QLabel:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        left = QVBoxLayout()
        left.setSpacing(2)
        title_label = QLabel(title, self)
        title_label.setObjectName("cardTitle")
        left.addWidget(title_label)
        if subtitle:
            sub_label = QLabel(subtitle, self)
            sub_label.setObjectName("cardSubtitle")
            left.addWidget(sub_label)
        row.addLayout(left, 1)
        if right_widget is not None:
            row.addWidget(right_widget, 0, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight)
        self._layout.addLayout(row)
        return title_label


class StatusPill(QFrame):
    """Compact pill badge with a colored status dot and label."""

    def __init__(
        self,
        text: str = "Off",
        dot_color: str = "#8A909A",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("statusPill")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 5, 12, 5)
        layout.setSpacing(6)
        self._dot = QLabel(self)
        self._dot.setFixedSize(8, 8)
        self._label = QLabel(text, self)
        self._label.setObjectName("statusPillLabel")
        layout.addWidget(self._dot)
        layout.addWidget(self._label)
        self.set_status(text, dot_color)

    @property
    def label(self) -> QLabel:
        return self._label

    def set_status(self, text: str, dot_color: str) -> None:
        self._label.setText(text)
        self._dot.setStyleSheet(f"background-color: {dot_color}; border-radius: 4px; border: none;")


class BasisTag(QLabel):
    """Compact attribution pill distinguishing Measured, Deterministic, and AI insights."""

    def __init__(self, basis: InsightBasis, parent: QWidget | None = None) -> None:
        super().__init__(basis, parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedHeight(20)
        self.set_basis(basis)

    def set_basis(self, basis: InsightBasis) -> None:
        self.setText(basis)
        if basis == "AI":
            bg, fg = "#111214", "#FFFFFF"
        elif basis == "Memory":
            bg, fg = "#F3E8FF", "#6B21A8"
        elif basis == "Deterministic":
            bg, fg = "#E8EEF7", "#1E3A5F"
        else:
            bg, fg = "#E7F6EC", "#166534"
        self.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border-radius: 10px; "
            "padding: 1px 8px; font-size: 10px; font-weight: 700;"
        )


class DarkFocusCard(QFrame):
    """High-contrast dark card echoing the reference layout's boarding-pass widget.

    Displays current/recent active application, observed category, session
    duration, continuity, context switches, and idle state. Never shows OCR text.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("darkCard")
        self._palette: ThemePalette = LIGHT_THEME
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        top_row = QHBoxLayout()
        self._heading = QLabel("Focus Session", self)
        self._heading.setStyleSheet(
            "color: #FFFFFF; font-size: 13px; font-weight: 700; background: transparent;"
        )
        self._state_badge = QLabel("Waiting", self)
        self._state_badge.setStyleSheet(
            "color: #D1D5DB; font-size: 11px; font-weight: 600; background: transparent;"
        )
        top_row.addWidget(self._heading)
        top_row.addStretch(1)
        top_row.addWidget(self._state_badge)
        layout.addLayout(top_row)

        route_row = QHBoxLayout()
        route_row.setSpacing(10)

        left_col = QVBoxLayout()
        left_col.setSpacing(2)
        self._app_code = QLabel("IDLE", self)
        self._app_code.setStyleSheet(
            "color: #FFFFFF; font-size: 20px; font-weight: 700; background: transparent;"
        )
        self._app_full = QLabel("No active session", self)
        self._app_full.setStyleSheet("color: #9CA3AF; font-size: 11px; background: transparent;")
        left_col.addWidget(self._app_code)
        left_col.addWidget(self._app_full)

        mid_pill = QLabel("→", self)
        mid_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        mid_pill.setFixedSize(32, 32)
        mid_pill.setStyleSheet(
            "background-color: #FFFFFF; color: #111214; border-radius: 16px; "
            "font-size: 14px; font-weight: 700;"
        )

        right_col = QVBoxLayout()
        right_col.setSpacing(2)
        self._cat_code = QLabel("—", self)
        self._cat_code.setAlignment(Qt.AlignmentFlag.AlignRight)
        self._cat_code.setStyleSheet(
            "color: #FFFFFF; font-size: 18px; font-weight: 700; background: transparent;"
        )
        self._cat_full = QLabel("Waiting for data", self)
        self._cat_full.setAlignment(Qt.AlignmentFlag.AlignRight)
        self._cat_full.setStyleSheet("color: #9CA3AF; font-size: 11px; background: transparent;")
        right_col.addWidget(self._cat_code)
        right_col.addWidget(self._cat_full)

        route_row.addLayout(left_col, 1)
        route_row.addWidget(mid_pill, 0, Qt.AlignmentFlag.AlignCenter)
        route_row.addLayout(right_col, 1)
        layout.addLayout(route_row)

        self._context_label = QLabel("", self)
        self._context_label.setWordWrap(True)
        self._context_label.setStyleSheet(
            "color: #D1D5DB; font-size: 11px; background: transparent;"
        )
        self._context_label.hide()
        layout.addWidget(self._context_label)

        divider = QFrame(self)
        divider.setFixedHeight(1)
        divider.setStyleSheet("background-color: #2A2E36; border: none;")
        layout.addWidget(divider)

        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(12)
        self._dur_val = self._mini_stat(bottom_row, "Duration", "—")
        self._switches_val = self._mini_stat(bottom_row, "Switches", "—")
        self._cont_val = self._mini_stat(bottom_row, "Continuity", "—", align_right=True)
        layout.addLayout(bottom_row)

    def _mini_stat(
        self,
        parent_layout: QHBoxLayout,
        label: str,
        value: str,
        *,
        align_right: bool = False,
    ) -> QLabel:
        col = QVBoxLayout()
        col.setSpacing(2)
        lbl = QLabel(label, self)
        lbl.setStyleSheet("color: #9CA3AF; font-size: 10px; background: transparent;")
        val = QLabel(value, self)
        val.setStyleSheet(
            "color: #FFFFFF; font-size: 13px; font-weight: 700; background: transparent;"
        )
        if align_right:
            lbl.setAlignment(Qt.AlignmentFlag.AlignRight)
            val.setAlignment(Qt.AlignmentFlag.AlignRight)
        col.addWidget(lbl)
        col.addWidget(val)
        parent_layout.addLayout(col, 1)
        return val

    def set_state(self, state: FocusSessionState | None) -> None:
        if state is None or not state.has_data:
            self._state_badge.setText("Waiting")
            self._app_code.setText("OFF")
            self._app_full.setText("No observations yet")
            self._cat_code.setText("—")
            self._cat_full.setText("Start monitoring to track")
            self._dur_val.setText("—")
            self._switches_val.setText("—")
            self._cont_val.setText("—")
            self._context_label.clear()
            self._context_label.hide()
            return

        app_name = state.active_application
        short_app, full_app = _format_site_or_app(
            app_name,
            state.current_website,
            state.current_activity,
        )
        short_cat = _format_category_badge(state.category_label)
        self._state_badge.setText("Idle" if state.is_idle else "Live")
        self._app_code.setText(short_app)
        self._app_full.setText(full_app[:34])
        self._cat_code.setText(short_cat)
        self._cat_full.setText(state.category_label[:28])
        self._dur_val.setText(_fmt_duration(state.session_seconds))
        self._switches_val.setText(str(state.context_switches))
        self._cont_val.setText(state.continuity_label)
        ctx_parts: list[str] = []
        if state.current_activity:
            ctx_parts.append(f"Activity: {state.current_activity}")
        if state.current_website:
            ctx_parts.append(f"Website: {state.current_website}")
        if ctx_parts:
            self._context_label.setText("  •  ".join(ctx_parts))
            self._context_label.show()
        else:
            self._context_label.clear()
            self._context_label.hide()

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette


class CollapsibleCard(SurfaceCard):
    """Expandable accordion card, collapsed by default for technical diagnostics."""

    def __init__(
        self,
        title: str,
        parent: QWidget | None = None,
        *,
        expanded: bool = False,
    ) -> None:
        super().__init__(parent, padding=16)
        self._expanded = bool(expanded)
        self._toggle = QPushButton(self)
        self._toggle.setObjectName("accordionToggle")
        self._toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self._toggle.clicked.connect(self._on_toggle)
        self._title_text = title
        self._body = QWidget(self)
        self._content_layout = QVBoxLayout(self._body)
        self._content_layout.setContentsMargins(0, 8, 0, 0)
        self._content_layout.setSpacing(6)
        self._layout.addWidget(self._toggle)
        self._layout.addWidget(self._body)
        self._sync_visibility()

    @property
    def content_layout(self) -> QVBoxLayout:
        return self._content_layout

    def set_expanded(self, expanded: bool) -> None:
        self._expanded = bool(expanded)
        self._sync_visibility()

    def _on_toggle(self) -> None:
        self._expanded = not self._expanded
        self._sync_visibility()

    def _sync_visibility(self) -> None:
        arrow = "−" if self._expanded else "+"
        self._toggle.setText(f"{arrow}  {self._title_text}")
        self._body.setVisible(self._expanded)
