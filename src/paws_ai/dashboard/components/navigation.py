"""Editorial top header bar and floating vertical navigation rail."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from paws_ai.core.paths import branding_logo_path
from paws_ai.dashboard.components.cards import StatusPill

SECTION_NAMES = (
    "Overview",
    "Activity",
    "AI Insights",
    "Memory",
    "Pet Studio",
    "Privacy",
    "Learning",
)


def _greeting_for_hour(hour: int) -> str:
    if hour < 12:
        return "Good Morning,"
    if hour < 17:
        return "Good Afternoon,"
    return "Good Evening,"


class TopHeaderBar(QWidget):
    """Reference-inspired top greeting row with floating status & action capsule."""

    toggle_monitoring_requested = Signal()
    toggle_theme_requested = Signal()
    open_settings_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 6)
        root.setSpacing(10)

        left = QVBoxLayout()
        left.setSpacing(2)
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        self._greeting_prefix = QLabel(_greeting_for_hour(datetime.now().hour), self)
        self._greeting_prefix.setObjectName("greetingPrefix")
        self._greeting_bold = QLabel("Focus & Insights", self)
        self._greeting_bold.setObjectName("greetingBold")
        title_row.addWidget(self._greeting_prefix)
        title_row.addWidget(self._greeting_bold)
        title_row.addStretch(1)
        left.addLayout(title_row)

        self._subtitle = QLabel("Loading local productivity summary...", self)
        self._subtitle.setObjectName("headerSubtitle")
        self._subtitle.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        left.addWidget(self._subtitle)
        root.addLayout(left, 1)

        capsule = QFrame(self)
        capsule.setObjectName("headerCapsule")
        capsule.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        cap_layout = QHBoxLayout(capsule)
        cap_layout.setContentsMargins(10, 7, 8, 7)
        cap_layout.setSpacing(8)

        self.monitoring_pill = StatusPill("Off", "#8A909A", capsule)
        self.monitoring_pill.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.ai_pill = StatusPill("Rules Only", "#64748B", capsule)
        self.ai_pill.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)

        self.monitoring_btn = QPushButton("Monitor", capsule)
        self.monitoring_btn.setObjectName("primaryButton")
        self.monitoring_btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.monitoring_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.monitoring_btn.setToolTip("Toggle local screen monitoring")
        self.monitoring_btn.clicked.connect(self.toggle_monitoring_requested.emit)

        self.theme_btn = QPushButton("Dark", capsule)
        self.theme_btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.theme_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.theme_btn.setToolTip("Switch light / dark theme")
        self.theme_btn.clicked.connect(self.toggle_theme_requested.emit)

        self.settings_btn = QPushButton("Settings", capsule)
        self.settings_btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_btn.setToolTip("Open AI provider settings")
        self.settings_btn.clicked.connect(self.open_settings_requested.emit)

        cap_layout.addWidget(self.monitoring_pill)
        cap_layout.addWidget(self.ai_pill)
        cap_layout.addWidget(self.monitoring_btn)
        cap_layout.addWidget(self.theme_btn)
        cap_layout.addWidget(self.settings_btn)
        root.addWidget(capsule, 0, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)

    def set_context(self, date_text: str, summary_text: str) -> None:
        self._greeting_prefix.setText(_greeting_for_hour(datetime.now().hour))
        self._subtitle.setText(f"{date_text}  •  {summary_text}")

    def set_monitoring_state(self, enabled: bool) -> None:
        if enabled:
            self.monitoring_pill.set_status("Active", "#15803D")
            self.monitoring_btn.setText("Pause")
        else:
            self.monitoring_pill.set_status("Off", "#8A909A")
            self.monitoring_btn.setText("Monitor")

    def set_ai_state(self, text: str, dot_color: str) -> None:
        self.ai_pill.set_status(text, dot_color)

    def set_theme_icon(self, theme_name: str) -> None:
        self.theme_btn.setText("Light" if theme_name == "dark" else "Dark")


class FloatingNavRail(QFrame):
    """Floating vertical pill navigation rail matching the reference sidebar."""

    toggle_pet_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("navRail")
        self.setFixedWidth(176)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 16, 12, 14)
        layout.setSpacing(12)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        mark = QLabel(self)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        mark.setFixedSize(38, 38)
        logo_path = branding_logo_path()
        pixmap = QPixmap(str(logo_path)) if logo_path.is_file() else QPixmap()
        if not pixmap.isNull():
            scaled = pixmap.scaled(
                32,
                32,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            mark.setPixmap(scaled)
            mark.setStyleSheet(
                "background-color: #000000; border-radius: 10px; "
                "border: 1px solid #2A2E35; padding: 2px;"
            )
        else:
            mark.setObjectName("brandMark")
            mark.setText("P")
        brand_col = QVBoxLayout()
        brand_col.setSpacing(0)
        name = QLabel("PAWS AI", self)
        name.setObjectName("brandTitle")
        tag = QLabel("Local First", self)
        tag.setObjectName("brandTag")
        brand_col.addWidget(name)
        brand_col.addWidget(tag)
        brand_row.addWidget(mark)
        brand_row.addLayout(brand_col, 1)
        layout.addLayout(brand_row)

        self.sidebar = QListWidget(self)
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        for section in SECTION_NAMES:
            self.sidebar.addItem(section)
        self.sidebar.setCurrentRow(0)
        layout.addWidget(self.sidebar, 1)

        self.monitoring_pill = StatusPill("Mon: Off", "#8A909A", self)
        layout.addWidget(self.monitoring_pill)

        self.pet_toggle_btn = QPushButton("Toggle Pet", self)
        self.pet_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pet_toggle_btn.clicked.connect(self.toggle_pet_requested.emit)
        layout.addWidget(self.pet_toggle_btn)

    def set_monitoring_active(self, enabled: bool) -> None:
        if enabled:
            self.monitoring_pill.set_status("Mon: Active", "#15803D")
        else:
            self.monitoring_pill.set_status("Mon: Off", "#8A909A")
