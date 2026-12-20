"""Liquid Glass Dashboard: Six sections with premium glassmorphism aesthetic.

Every number and status shown here comes from SQLite or live service state.
Monitoring stays off unless the user confirms it, and deletion requires a
confirmation step. Glass effects use layered gradients, luminous borders,
and animated shadows for depth.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import TYPE_CHECKING

from PySide6.QtCore import (
    QEasingCurve,
    QObject,
    QParallelAnimationGroup,
    QPropertyAnimation,
    QRectF,
    Qt,
    QTimer,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPen,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from paws_ai.dashboard.charts import CategoryBarChart, DailyUsageChart
from paws_ai.dashboard.components import ACCENT_AMBER as _COMP_AMBER
from paws_ai.dashboard.components import ACCENT_BLUE as _COMP_BLUE
from paws_ai.dashboard.components import ACCENT_CYAN as _COMP_CYAN
from paws_ai.dashboard.components import ACCENT_GREEN as _COMP_GREEN
from paws_ai.dashboard.components import BG_SIDEBAR as _COMP_SIDEBAR
from paws_ai.dashboard.components import BORDER_SUBTLE as _COMP_BORDER
from paws_ai.dashboard.components import TEXT_MUTED as _COMP_MUTED
from paws_ai.dashboard.components import TEXT_PRIMARY as _COMP_TEXT
from paws_ai.dashboard.components import (
    ActivityTimeline,
    ConnectionStatus,
    InsightPanel,
    MetricCard,
    PremiumCard,
    SectionHeader,
    StatusIndicator,
)
from paws_ai.dashboard.data import DashboardData, DashboardSnapshot, DaySnapshot
from paws_ai.dashboard.workers import DashboardWorkerManager
from paws_ai.intelligence.settings import LocalAISettings
from paws_ai.intelligence.settings_store import LocalAISettingsStore
from paws_ai.pet.preferences import Personality, PetPreferences
from paws_ai.pet.preferences_store import PetPreferencesStore
from paws_ai.storage.retention_settings import (
    DETAIL_MAX_HOURS,
    DETAIL_MIN_HOURS,
    SUMMARY_MAX_DAYS,
    SUMMARY_MIN_DAYS,
    RetentionSettings,
    RetentionSettingsStore,
)

if TYPE_CHECKING:
    pass


# ──────────────────────────────────────────────────────────────────────────────
# DESIGN TOKENS (Premium macOS-inspired dark interface)
# ──────────────────────────────────────────────────────────────────────────────

_FONT_FAMILY = '"Segoe UI Variable Text", "Segoe UI", "Helvetica Neue", Arial, sans-serif'

# Colors - refined for premium feel
_BG_BASE = "#090C12"
_BG_SURFACE = "#0D121A"
_BG_SURFACE_RAISED = "#121A2A"
_BG_CARD = "#0E151F"
_TEXT_PRIMARY = "#F2F5FA"
_TEXT_SECONDARY = "#A3ADC5"
_TEXT_MUTED = "#6E7D96"
_ACCENT_BLUE = "#5EA6FF"
_ACCENT_CYAN = "#00D8EE"
_ACCENT_GREEN = "#50E3B0"
_ACCENT_AMBER = "#FFC050"
_ACCENT_ROSE = "#FF7AA0"
_ACCENT_VIOLET = "#B08DFF"

# Glass gradients - more subtle and premium
_GLASS_ELEVATED = (
    "qlineargradient(x1:0, y1:0, x2:0, y2:1, "
    "stop:0 rgba(255,255,255,0.08), "
    "stop:0.4 rgba(255,255,255,0.04), "
    "stop:1 rgba(255,255,255,0.015))"
)
_GLASS_SUBTLE = (
    "qlineargradient(x1:0, y1:0, x2:0, y2:1, "
    "stop:0 rgba(255,255,255,0.04), "
    "stop:1 rgba(255,255,255,0.01))"
)
_GLASS_INTERACTIVE = (
    "qlineargradient(x1:0, y1:0, x2:0, y2:1, "
    "stop:0 rgba(255,255,255,0.07), "
    "stop:1 rgba(255,255,255,0.025))"
)
_GLASS_INTERACTIVE_HOVER = (
    "qlineargradient(x1:0, y1:0, x2:0, y2:1, "
    "stop:0 rgba(255,255,255,0.12), "
    "stop:1 rgba(255,255,255,0.05))"
)
_GLASS_ACCENT_BLUE = (
    "qlineargradient(x1:0, y1:0, x2:0, y2:1, "
    "stop:0 rgba(94,166,255,0.18), "
    "stop:1 rgba(94,166,255,0.05))"
)
_GLASS_ACCENT_GREEN = (
    "qlineargradient(x1:0, y1:0, x2:0, y2:1, "
    "stop:0 rgba(80,227,176,0.18), "
    "stop:1 rgba(80,227,176,0.05))"
)
_GLASS_ACCENT_AMBER = (
    "qlineargradient(x1:0, y1:0, x2:0, y2:1, "
    "stop:0 rgba(255,192,80,0.18), "
    "stop:1 rgba(255,192,80,0.05))"
)
_GLASS_ACCENT_ROSE = (
    "qlineargradient(x1:0, y1:0, x2:0, y2:1, "
    "stop:0 rgba(255,122,160,0.18), "
    "stop:1 rgba(255,122,160,0.05))"
)
_GLASS_ACCENT_VIOLET = (
    "qlineargradient(x1:0, y1:0, x2:0, y2:1, "
    "stop:0 rgba(176,141,255,0.18), "
    "stop:1 rgba(176,141,255,0.05))"
)

_BORDER_SUBTLE = "rgba(255,255,255,0.04)"
_BORDER_DEFAULT = "rgba(255,255,255,0.08)"
_BORDER_HIGHLIGHT = "rgba(255,255,255,0.16)"
_BORDER_TOP = "rgba(255,255,255,0.25)"

_SECTIONS = ("Overview", "Activity", "AI Insights", "Memory", "Pet Studio", "Privacy")

# Spacing system
_SPACING_XS = 4
_SPACING_SM = 8
_SPACING_MD = 16
_SPACING_LG = 24
_SPACING_XL = 32
_SPACING_XXL = 48

# Border radius
_RADIUS_SM = 8
_RADIUS_MD = 12
_RADIUS_LG = 16
_RADIUS_XL = 20
_RADIUS_PILL = 100

# Animation durations
_ANIM_FAST = 120
_ANIM_NORMAL = 200
_ANIM_SLOW = 350
_ANIM_ENTRANCE = 500
_STAGGER_DELAY = 60


# ──────────────────────────────────────────────────────────────────────────────
# STYLESHEET
# ──────────────────────────────────────────────────────────────────────────────

_STYLE = f"""
/* ─── Base ─── */
QMainWindow, #root {{
    background: {_BG_BASE};
    font-family: {_FONT_FAMILY};
}}
QWidget {{ font-family: {_FONT_FAMILY}; color: {_TEXT_PRIMARY}; }}

/* ─── Sidebar ─── */
QListWidget#sidebar {{
    background: {_BG_SURFACE};
    border-right: 1px solid {_BORDER_SUBTLE};
    color: {_TEXT_SECONDARY};
    font-size: 13px;
    padding: {_SPACING_LG}px {_SPACING_MD}px;
    outline: none;
}}
QListWidget#sidebar::item {{
    padding: {_SPACING_MD}px {_SPACING_LG}px;
    border-radius: {_RADIUS_MD}px;
    margin: {_SPACING_XS}px {_SPACING_MD}px;
    background: transparent;
}}
QListWidget#sidebar::item:hover {{
    background: rgba(255,255,255,0.05);
    color: {_TEXT_PRIMARY};
}}
QListWidget#sidebar::item:selected {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 rgba(94,166,255,0.22), stop:1 rgba(0,216,238,0.12));
    color: {_TEXT_PRIMARY};
    border: 1px solid rgba(94,166,255,0.25);
}}

/* ─── Glass Cards ─── */
QFrame.glass-elevated {{
    background: {_GLASS_ELEVATED};
    border: 1px solid {_BORDER_DEFAULT};
    border-top: 1px solid {_BORDER_TOP};
    border-radius: {_RADIUS_XL}px;
}}
QFrame.glass-subtle {{
    background: {_GLASS_SUBTLE};
    border: 1px solid {_BORDER_SUBTLE};
    border-top: 1px solid rgba(255,255,255,0.12);
    border-radius: {_RADIUS_LG}px;
}}
QFrame.glass-interactive {{
    background: {_GLASS_INTERACTIVE};
    border: 1px solid {_BORDER_DEFAULT};
    border-top: 1px solid {_BORDER_TOP};
    border-radius: {_RADIUS_MD}px;
}}
QFrame.glass-interactive:hover {{
    background: {_GLASS_INTERACTIVE_HOVER};
    border-color: {_BORDER_HIGHLIGHT};
}}
QFrame.glass-accent-blue {{
    background: {_GLASS_ACCENT_BLUE};
    border-color: rgba(94,166,255,0.35);
}}
QFrame.glass-accent-green {{
    background: {_GLASS_ACCENT_GREEN};
    border-color: rgba(80,227,176,0.35);
}}
QFrame.glass-accent-amber {{
    background: {_GLASS_ACCENT_AMBER};
    border-color: rgba(255,192,80,0.35);
}}
QFrame.glass-accent-rose {{
    background: {_GLASS_ACCENT_ROSE};
    border-color: rgba(255,122,160,0.35);
}}
QFrame.glass-accent-violet {{
    background: {_GLASS_ACCENT_VIOLET};
    border-color: rgba(176,141,255,0.35);
}}

/* ─── Labels ─── */
QLabel {{ color: {_TEXT_PRIMARY}; background: transparent; }}
QLabel.muted {{ color: {_TEXT_MUTED}; }}
QLabel.secondary {{ color: {_TEXT_SECONDARY}; }}
QLabel.value {{ font-size: 32px; font-weight: 700; color: {_TEXT_PRIMARY}; }}
QLabel.value-sm {{
        font-size: 22px; font-weight: 600; color: {_TEXT_PRIMARY};
    }}
QLabel.caption {{ font-size: 11px; color: {_TEXT_MUTED}; }}
QLabel.title {{
    font-size: 11px; font-weight: 600; color: {_TEXT_SECONDARY};
    text-transform: uppercase; letter-spacing: 0.6px;
}}
QLabel.section-title {{
        font-size: 28px; font-weight: 700; color: {_TEXT_PRIMARY};
    }}
QLabel.badge {{
    font-size: 10px; font-weight: 600;
    padding: 3px 10px; border-radius: {_RADIUS_PILL}px;
    background: rgba(255,255,255,0.08);
}}

/* ─── Buttons ─── */
QPushButton {{
    background: {_GLASS_INTERACTIVE};
    border: 1px solid {_BORDER_DEFAULT};
    border-top: 1px solid {_BORDER_TOP};
    border-radius: {_RADIUS_MD}px;
    color: {_TEXT_PRIMARY};
    padding: 10px 20px;
    font-size: 13px;
    font-weight: 500;
}}
QPushButton:hover {{
    background: {_GLASS_INTERACTIVE_HOVER};
    border-color: {_BORDER_HIGHLIGHT};
}}
QPushButton:pressed {{ background: rgba(255,255,255,0.04); }}
QPushButton:disabled {{
    color: {_TEXT_MUTED};
    background: rgba(255,255,255,0.02);
    border-color: {_BORDER_SUBTLE};
}}
QPushButton#primary {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {_ACCENT_BLUE}, stop:1 {_ACCENT_CYAN});
    border: none;
    color: #090C12;
    font-weight: 600;
    border-radius: {_RADIUS_MD}px;
}}
QPushButton#primary:hover {{ filter: brightness(1.08); }}
QPushButton#danger {{
    background: qlineargradient(
        x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(255,122,160,0.25),
        stop:1 rgba(255,122,160,0.08)
    );
    border-color: rgba(255,122,160,0.45);
    color: #FFB3C6;
    border-radius: {_RADIUS_MD}px;
}}
QPushButton#danger:hover {{
    background: qlineargradient(
        x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(255,122,160,0.4),
        stop:1 rgba(255,122,160,0.15)
    );
}}

/* ─── Inputs ─── */
QComboBox, QDoubleSpinBox, QSlider {{
    background: {_GLASS_SUBTLE};
    border: 1px solid {_BORDER_DEFAULT};
    border-radius: {_RADIUS_MD}px;
    color: {_TEXT_PRIMARY};
    padding: 8px 12px;
    font-size: 13px;
}}
QComboBox:hover, QDoubleSpinBox:hover {{ border-color: {_BORDER_HIGHLIGHT}; }}
QComboBox:focus, QDoubleSpinBox:focus {{ border-color: {_ACCENT_BLUE}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{
    image: none;
    border-left: 5px solid transparent;
    border-right: 5px solid transparent;
    border-top: 6px solid {_TEXT_SECONDARY};
    margin-right: 8px;
}}
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
    border: none; background: transparent; width: 20px;
}}
QSlider::groove:horizontal {{
    height: 4px;
    background: rgba(255,255,255,0.06);
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    width: 18px; height: 18px; margin: -7px 0; border-radius: 9px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {_ACCENT_BLUE}, stop:1 {_ACCENT_CYAN});
    border: 2px solid #090C12;
}}
QSlider::handle:horizontal:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 #7AB0FF, stop:1 #3AE8F0);
}}
QSlider::sub-page:horizontal {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {_ACCENT_BLUE}, stop:1 {_ACCENT_CYAN});
    border-radius: 2px;
}}

/* ─── CheckBox (GlassSwitch uses custom paint, this is fallback) ─── */
QCheckBox {{ spacing: {_SPACING_MD}px; color: {_TEXT_PRIMARY}; }}
QCheckBox::indicator {{
    width: 20px; height: 20px; border-radius: 6px;
    border: 2px solid {_BORDER_DEFAULT};
    background: {_GLASS_SUBTLE};
}}
QCheckBox::indicator:hover {{ border-color: {_BORDER_HIGHLIGHT}; }}
QCheckBox::indicator:checked {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {_ACCENT_BLUE}, stop:1 {_ACCENT_CYAN});
    border-color: {_ACCENT_BLUE};
    image: url(data:image/svg+xml;base64,
        PHN2ZyB3aWR0aD0iMTIiIGhlaWdodD0iOSIgdmlld0JveD0iMCAwIDEyIDki
        IGZpbGw9Im5vbmUiIHhtbG5zPSJodHRwOi8vd3d3LnczLm9yZy8yMDAwL3N2ZyI+
        PHBhdGggZD0iTTEgNC41TDQuNSA4TDExIDEiIHN0cm9rZT0iIzAwMDAwMCIgc3Ry
        b2tlLXdpZHRoPSIyIiBzdHJva2UtbGluZWNhcD0icm91bmQiLz48L3N2Zz4=);
}}


/* ─── Tables ─── */
QTableWidget {{
    background: transparent;
    border: none;
    color: {_TEXT_PRIMARY};
    gridline-color: transparent;
    outline: none;
    alternate-background-color: rgba(255,255,255,0.015);
}}
QTableWidget::item {{
    padding: {_SPACING_MD}px {_SPACING_LG}px;
    border-bottom: 1px solid {_BORDER_SUBTLE};
}}
QTableWidget::item:selected {{
    background: rgba(94,166,255,0.12);
}}
QHeaderView::section {{
    background: transparent;
    color: {_TEXT_MUTED};
    border: none;
    border-bottom: 1px solid {_BORDER_SUBTLE};
    padding: {_SPACING_MD}px {_SPACING_LG}px;
    font-size: 10px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.6px;
}}

/* ─── List Widget (AI Insights) ─── */
QListWidget#aiList {{
    background: transparent;
    border: none;
    color: {_TEXT_PRIMARY};
    outline: none;
    padding: {_SPACING_SM}px;
}}
QListWidget#aiList::item {{ padding: 10px 14px; border-radius: {_RADIUS_MD}px; }}
QListWidget#aiList::item:hover {{ background: rgba(255,255,255,0.03); }}

/* ─── Scrollbars ─── */
QScrollBar:vertical {{
    background: transparent; width: 6px; margin: 0;
}}
QScrollBar::handle:vertical {{
    background: rgba(255,255,255,0.12);
    border-radius: 3px; min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{
    background: rgba(255,255,255,0.22);
}}
QScrollBar::add-line:vertical,
QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{
    background: transparent; height: 6px; margin: 0;
}}
QScrollBar::handle:horizontal {{
    background: rgba(255,255,255,0.12);
    border-radius: 3px; min-width: 30px;
}}
QScrollBar::handle:horizontal:hover {{
    background: rgba(255,255,255,0.22);
}}
QScrollBar::add-line:horizontal,
QScrollBar::sub-line:horizontal {{ width: 0; }}

/* ─── ProgressBar ─── */
QProgressBar {{
    background: {_GLASS_SUBTLE};
    border: 1px solid {_BORDER_DEFAULT};
    border-radius: {_RADIUS_PILL}px;
    text-align: center;
    color: {_TEXT_PRIMARY};
    font-size: 11px;
    font-weight: 500;
}}
QProgressBar::chunk {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {_ACCENT_BLUE}, stop:1 {_ACCENT_CYAN});
    border-radius: {_RADIUS_PILL}px;
}}

/* ─── Reduced Motion ─── */
@media (prefers-reduced-motion: reduce) {{
    * {{
        animation-duration: 0.01ms !important;
        transition-duration: 0.01ms !important;
    }}
}}
"""


# ──────────────────────────────────────────────────────────────────────────────
# UTILITY FUNCTIONS
# ──────────────────────────────────────────────────────────────────────────────

def format_duration(seconds: float) -> str:
    total = int(max(0.0, seconds))
    hours, remainder = divmod(total, 3600)
    minutes = remainder // 60
    if hours:
        return f"{hours}h {minutes:02d}m"
    return f"{minutes}m"


def format_duration_compact(seconds: float) -> str:
    """Compact format for small spaces."""
    total = int(max(0.0, seconds))
    hours, remainder = divmod(total, 3600)
    minutes = remainder // 60
    if hours:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"


# ──────────────────────────────────────────────────────────────────────────────
# GLASS CARD COMPONENTS
# ──────────────────────────────────────────────────────────────────────────────

class GlassCard(QFrame):
    """Base glass card with hover lift animation and entrance animation."""

    def __init__(
        self,
        variant: str = "elevated",
        parent: QWidget | None = None,
        animate_entrance: bool = True,
        entrance_delay: int = 0,
    ) -> None:
        super().__init__(parent)
        self._variant = variant
        self._hover_shadow: QGraphicsDropShadowEffect | None = None
        self._lift_animation: QPropertyAnimation | None = None
        self._opacity_effect: QGraphicsOpacityEffect | None = None
        self._entrance_animation: QPropertyAnimation | None = None
        self._animate_entrance = animate_entrance
        self._entrance_delay = entrance_delay
        self._graphics_effects: list[QObject] = []

        self.setObjectName(f"glass-{variant}")
        self.setProperty("class", f"glass-{variant}")
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self._setup_shadow()
        if animate_entrance:
            self._setup_entrance()

    def _setup_shadow(self) -> None:
        self._hover_shadow = QGraphicsDropShadowEffect(self)
        self._hover_shadow.setBlurRadius(24)
        self._hover_shadow.setOffset(0, 8)
        self._hover_shadow.setColor(QColor(0, 0, 0, 100))
        self.setGraphicsEffect(self._hover_shadow)

    def _setup_entrance(self) -> None:
        self._opacity_effect = QGraphicsOpacityEffect(self)
        self._opacity_effect.setOpacity(0.0)
        # Use a combined approach: keep shadow for hover, use opacity for entrance
        self._entrance_animation = QPropertyAnimation(self._opacity_effect, b"opacity", self)
        self._entrance_animation.setDuration(_ANIM_ENTRANCE)
        self._entrance_animation.setStartValue(0.0)
        self._entrance_animation.setEndValue(1.0)
        self._entrance_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        # Clean up opacity effect when entrance completes
        self._entrance_animation.finished.connect(self._on_entrance_finished)
        QTimer.singleShot(self._entrance_delay, self._entrance_animation.start)

    def _on_entrance_finished(self) -> None:
        """Clean up entrance opacity effect, restore shadow for hover."""
        if self._opacity_effect:
            self.setGraphicsEffect(self._hover_shadow)
            self._opacity_effect = None
        if self._entrance_animation:
            self._entrance_animation.finished.disconnect(self._on_entrance_finished)

    def enterEvent(self, event) -> None:  # noqa: N802
        if self._hover_shadow:
            self._animate_shadow(0, 12, 36)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hover_shadow:
            self._animate_shadow(8, 24, 24)
        super().leaveEvent(event)

    def _animate_shadow(self, offset_y: float, blur: float, duration: int = _ANIM_NORMAL) -> None:
        if not self._hover_shadow:
            return
        try:
            # Check if the shadow effect is still valid (not deleted by C++)
            _ = self._hover_shadow.blurRadius()
        except RuntimeError:
            # Shadow effect was deleted, recreate it
            self._hover_shadow = QGraphicsDropShadowEffect(self)
            self._hover_shadow.setOffset(0, offset_y)
            self._hover_shadow.setBlurRadius(blur)
            self._hover_shadow.setColor(QColor(0, 0, 0, 60))
            self.setGraphicsEffect(self._hover_shadow)
            return

        if self._lift_animation:
            self._lift_animation.stop()
        self._lift_animation = QPropertyAnimation(self._hover_shadow, b"blurRadius", self)
        self._lift_animation.setDuration(duration)
        self._lift_animation.setStartValue(self._hover_shadow.blurRadius())
        self._lift_animation.setEndValue(blur)
        self._lift_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._lift_animation.start()
        self._hover_shadow.setOffset(0, offset_y)

    def closeEvent(self, event) -> None:  # noqa: N802
        """Clean up animations on close."""
        if self._lift_animation:
            self._lift_animation.stop()
        if self._entrance_animation:
            self._entrance_animation.stop()
        super().closeEvent(event)


class StatCard(GlassCard):
    """Animated stat card with title, value, caption, and optional trend indicator."""

    def __init__(
        self,
        title: str,
        value: str = "—",
        caption: str = "",
        variant: str = "elevated",
        accent_color: str | None = None,
        trend: str | None = None,
        trend_up: bool = True,
        parent: QWidget | None = None,
        entrance_delay: int = 0,
    ) -> None:
        super().__init__(variant, parent, True, entrance_delay)
        self._target_value = value
        self._current_value = value
        self._animating = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(_SPACING_LG, _SPACING_LG, _SPACING_LG, _SPACING_LG)
        layout.setSpacing(_SPACING_SM)

        # Title
        self._title_label = QLabel(title)
        self._title_label.setProperty("class", "title")
        layout.addWidget(self._title_label)

        # Value with optional trend
        value_row = QHBoxLayout()
        value_row.setSpacing(_SPACING_SM)
        self._value_label = QLabel(value)
        self._value_label.setProperty("class", "value")
        self._value_label.setWordWrap(True)
        # Expose for test compatibility
        self.value_label = self._value_label
        value_row.addWidget(self._value_label, 1)

        if trend:
            self._trend_label = QLabel(trend)
            self._trend_label.setProperty("class", "caption")
            self._trend_label.setStyleSheet(
                f"color: {_ACCENT_GREEN if trend_up else _ACCENT_ROSE}; font-weight: 600;"
            )
            value_row.addWidget(self._trend_label, 0, Qt.AlignmentFlag.AlignBottom)
        else:
            self._trend_label = None

        layout.addLayout(value_row)

        if caption:
            self._caption_label = QLabel(caption)
            self._caption_label.setProperty("class", "caption")
            self._caption_label.setWordWrap(True)
            layout.addWidget(self._caption_label)

        # Accent line at bottom
        if accent_color:
            self._accent_line = QFrame()
            self._accent_line.setFixedHeight(3)
            self._accent_line.setStyleSheet(
                f"background: {accent_color}; border-radius: 1.5px; border: none;"
            )
            layout.addWidget(self._accent_line)

    def set_value(self, value: str, animate: bool = True) -> None:
        self._target_value = value
        if animate and not self._animating:
            self._animate_counter(value)
        else:
            self._value_label.setText(value)
            self._current_value = value

    def _animate_counter(self, target: str) -> None:
        # Extract numeric value for animation
        try:
            target_num = float(''.join(c for c in target if c.isdigit() or c == '.'))
        except ValueError:
            self._value_label.setText(target)
            self._current_value = target
            return

        self._animating = True
        start_num = float(''.join(c for c in self._current_value if c.isdigit() or c == '.') or 0)
        duration = 800
        steps = 30
        step_duration = duration // steps

        def animate_step(step: int) -> None:
            if step > steps:
                self._value_label.setText(target)
                self._current_value = target
                self._animating = False
                return
            progress = step / steps
            eased = 1 - (1 - progress) ** 3  # ease-out-cubic
            current = start_num + (target_num - start_num) * eased
            self._value_label.setText(f"{current:.1f}" if '.' in target else f"{int(current)}")
            QTimer.singleShot(step_duration, lambda: animate_step(step + 1))

        animate_step(1)

    def closeEvent(self, event) -> None:  # noqa: N802
        """Clean up animations on close."""
        self._animating = False
        super().closeEvent(event)


class PulseRing(QFrame):
    """Animated pulse ring for status indicators."""

    def __init__(
        self,
        color: str = _ACCENT_GREEN,
        size: int = 48,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._color = color
        self._size = size
        self.setFixedSize(size, size)
        self._radius = 0
        self._opacity = 0.6
        self._animation_group: QParallelAnimationGroup | None = None
        self._start_animation()

    def _start_animation(self) -> None:
        self._animation_group = QParallelAnimationGroup(self)

        # Radius animation
        radius_anim = QPropertyAnimation(self, b"_radius", self)
        radius_anim.setDuration(2000)
        radius_anim.setStartValue(self._size * 0.15)
        radius_anim.setEndValue(self._size * 0.5)
        radius_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        radius_anim.setLoopCount(-1)

        # Opacity animation
        opacity_anim = QPropertyAnimation(self, b"_opacity", self)
        opacity_anim.setDuration(2000)
        opacity_anim.setStartValue(0.5)
        opacity_anim.setEndValue(0.0)
        opacity_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        opacity_anim.setLoopCount(-1)

        self._animation_group.addAnimation(radius_anim)
        self._animation_group.addAnimation(opacity_anim)
        self._animation_group.start()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        center = self.rect().center()
        pen = QPen(QColor(self._color))
        pen.setWidth(2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        radius = int(self._size * 0.15 + self._radius)
        painter.drawEllipse(center, radius, radius)
        painter.end()

    def get_radius(self) -> float:
        return self._radius

    def set_radius(self, value: float) -> None:
        self._radius = value
        self.update()

    def get_opacity(self) -> float:
        return self._opacity

    def set_opacity(self, value: float) -> None:
        self._opacity = value
        self.update()

    radius = property(get_radius, set_radius)
    opacity = property(get_opacity, set_opacity)

    def closeEvent(self, event) -> None:  # noqa: N802
        """Clean up animation group on close."""
        if self._animation_group:
            self._animation_group.stop()
            self._animation_group = None
        super().closeEvent(event)


class GlassSwitch(QCheckBox):
    """Animated toggle switch with glass styling."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._thumb_position = 0.0
        self._animation: QPropertyAnimation | None = None
        self.toggled.connect(self._on_toggled)

    def _on_toggled(self, checked: bool) -> None:
        if self._animation:
            self._animation.stop()
        self._animation = QPropertyAnimation(self, b"_thumb_position", self)
        self._animation.setDuration(200)
        self._animation.setStartValue(self._thumb_position)
        self._animation.setEndValue(1.0 if checked else 0.0)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._animation.start()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        track_height = 24
        track_width = 48
        thumb_size = 20
        margin = 2

        # Track
        track_rect = QRectF(0, (self.height() - track_height) / 2, track_width, track_height)
        track_radius = track_height / 2

        track_color = QColor(_ACCENT_BLUE) if self.isChecked() else QColor(255, 255, 255, 30)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(track_color)
        painter.drawRoundedRect(track_rect, track_radius, track_radius)

        # Thumb
        thumb_x = (
            track_rect.left()
            + margin
            + self._thumb_position * (track_width - thumb_size - 2 * margin)
        )
        thumb_y = track_rect.top() + margin
        thumb_rect = QRectF(thumb_x, thumb_y, thumb_size, thumb_size)

        thumb_gradient = QLinearGradient(thumb_rect.topLeft(), thumb_rect.bottomRight())
        thumb_gradient.setColorAt(0, QColor(255, 255, 255, 240))
        thumb_gradient.setColorAt(1, QColor(255, 255, 255, 200))

        painter.setBrush(QBrush(thumb_gradient))
        painter.setPen(QPen(QColor(255, 255, 255, 50), 1))
        painter.drawEllipse(thumb_rect)

        # Label
        if self.text():
            painter.setPen(QColor(_TEXT_PRIMARY))
            font = QFont()
            font.setPointSize(13)
            painter.setFont(font)
            label_rect = QRectF(
                track_width + 12, 0, self.width() - track_width - 12, self.height()
            )
            painter.drawText(
                label_rect,
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                self.text(),
            )

        painter.end()

    def get_thumb_position(self) -> float:
        return self._thumb_position

    def set_thumb_position(self, value: float) -> None:
        self._thumb_position = value
        self.update()

    thumb_position = property(get_thumb_position, set_thumb_position)

    def sizeHint(self):
        from PySide6.QtCore import QSize
        return QSize(200, 32)

    def closeEvent(self, event) -> None:  # noqa: N802
        """Clean up animation on close."""
        if self._animation:
            self._animation.stop()
        super().closeEvent(event)


class GlassAccordion(QWidget):
    """Collapsible glass section with smooth height animation."""

    def __init__(
        self,
        title: str,
        icon: str = "",
        accent_color: str = _ACCENT_BLUE,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._accent_color = accent_color
        self._expanded = False
        self._content_height = 0
        self._animation: QPropertyAnimation | None = None

        self._header = QPushButton()
        self._header.setCursor(Qt.CursorShape.PointingHandCursor)
        self._header.setCheckable(True)
        self._header.setStyleSheet("""
            QPushButton {
                background: transparent;
                border: none;
                text-align: left;
                padding: 0;
            }
        """)

        header_layout = QHBoxLayout(self._header)
        header_layout.setContentsMargins(16, 14, 16, 14)
        header_layout.setSpacing(12)

        if icon:
            icon_label = QLabel(icon)
            icon_label.setStyleSheet(f"font-size: 18px; color: {accent_color};")
            header_layout.addWidget(icon_label)

        title_label = QLabel(title)
        title_label.setProperty("class", "title")
        title_label.setStyleSheet(f"font-size: 14px; font-weight: 600; color: {_TEXT_PRIMARY};")
        header_layout.addWidget(title_label, 1)

        self._chevron = QLabel("▼")
        self._chevron.setStyleSheet(f"color: {_TEXT_MUTED}; font-size: 10px;")
        header_layout.addWidget(self._chevron)

        self._header.clicked.connect(self._toggle)

        self._content = QWidget()
        self._content.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self._content_layout = QVBoxLayout(self._content)
        self._content_layout.setContentsMargins(16, 0, 16, 16)
        self._content_layout.setSpacing(8)
        self._content.setMaximumHeight(0)

        # Accent line
        self._accent_line = QFrame()
        self._accent_line.setFixedHeight(2)
        self._accent_line.setStyleSheet(
            "background: " + accent_color + "; border-radius: 1px; border: none;"
        )
        self._accent_line.hide()

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        main_layout.addWidget(self._header)
        main_layout.addWidget(self._accent_line)
        main_layout.addWidget(self._content)

    def _toggle(self) -> None:
        self._expanded = not self._expanded
        self._header.setChecked(self._expanded)

        # Animate chevron
        self._chevron.setText("▲" if self._expanded else "▼")

        # Show/hide accent line
        self._accent_line.setVisible(self._expanded)

        # Animate content height
        if self._animation:
            self._animation.stop()

        if self._expanded:
            self._content.setMaximumHeight(10000)
            self._content_height = self._content.sizeHint().height()
            self._content.setMaximumHeight(0)

            self._animation = QPropertyAnimation(self._content, b"maximumHeight", self)
            self._animation.setDuration(300)
            self._animation.setStartValue(0)
            self._animation.setEndValue(self._content_height)
            self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        else:
            self._animation = QPropertyAnimation(self._content, b"maximumHeight", self)
            self._animation.setDuration(250)
            self._animation.setStartValue(self._content_height)
            self._animation.setEndValue(0)
            self._animation.setEasingCurve(QEasingCurve.Type.InCubic)

        self._animation.start()

    def add_widget(self, widget: QWidget) -> None:
        self._content_layout.addWidget(widget)

    def add_layout(self, layout: QVBoxLayout) -> None:
        self._content_layout.addLayout(layout)

    @property
    def content_layout(self) -> QVBoxLayout:
        return self._content_layout

    def closeEvent(self, event) -> None:  # noqa: N802
        """Clean up animation on close."""
        if self._animation:
            self._animation.stop()
        super().closeEvent(event)


class GlassChip(QFrame):
    """Removable glass chip/tag."""

    def __init__(self, text: str, removable: bool = True, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("class", "glass-interactive")
        self.setFixedHeight(32)
        self._removable = removable

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 8, 0)
        layout.setSpacing(8)

        self._text_label = QLabel(text)
        self._text_label.setStyleSheet(f"color: {_TEXT_PRIMARY}; font-size: 12px;")
        layout.addWidget(self._text_label)

        if removable:
            self._remove_btn = QPushButton("×")
            self._remove_btn.setFixedSize(20, 20)
            self._remove_btn.setStyleSheet("""
                QPushButton {
                    background: transparent;
                    border: none;
                    border-radius: 10px;
                    color: #9AA6B8;
                    font-size: 16px;
                    font-weight: bold;
                    padding: 0;
                }
                QPushButton:hover {
                    background: rgba(255,107,157,0.2);
                    color: #FF6B9D;
                }
            """)
            self._remove_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            layout.addWidget(self._remove_btn)

    def remove_button(self) -> QPushButton | None:
        return getattr(self, '_remove_btn', None)


# ──────────────────────────────────────────────────────────────────────────────
# SECTION BUILDERS - HELPER FUNCTIONS
# ──────────────────────────────────────────────────────────────────────────────

def _page_title(text: str) -> QLabel:
    label = QLabel(text)
    label.setProperty("class", "section-title")
    return label


def _section_subtitle(text: str) -> QLabel:
    label = QLabel(text)
    label.setProperty("class", "muted")
    label.setStyleSheet(f"color: {_TEXT_MUTED}; font-size: 14px;")
    return label


def _divider() -> QFrame:
    frame = QFrame()
    frame.setFixedHeight(1)
    frame.setStyleSheet(f"background: {_BORDER_SUBTLE}; border: none;")
    return frame


# ──────────────────────────────────────────────────────────────────────────────
# MAIN DASHBOARD WINDOW
# ──────────────────────────────────────────────────────────────────────────────

class DashboardWindow(QMainWindow):
    """Sidebar navigation over six sections with Liquid Glass aesthetic."""

    def __init__(
        self,
        data: DashboardData,
        *,
        today_provider: Callable[[], date] = date.today,
        monitoring=None,
        intelligence=None,
        pet=None,
        preferences_store: PetPreferencesStore | None = None,
        intelligence_store: LocalAISettingsStore | None = None,
        retention_store: RetentionSettingsStore | None = None,
        detail_retention_hours: float = 24.0,
        summary_retention_days: float = 40.0,
        excluded_processes: tuple[str, ...] = (),
        sensitive_title_terms: tuple[str, ...] = (),
        confirm: Callable[[str, str], bool] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("PAWS AI")
        self.resize(1200, 800)
        self.setMinimumSize(900, 600)
        self.setStyleSheet(_STYLE)

        self._data = data
        self._today_provider = today_provider
        self._monitoring = monitoring
        self._intelligence = intelligence
        self._pet = pet
        self._preferences_store = preferences_store
        self._intelligence_store = intelligence_store
        self._retention_store = retention_store
        self._detail_retention_hours = detail_retention_hours
        self._summary_retention_days = summary_retention_days
        self._excluded_processes = excluded_processes
        self._sensitive_title_terms = sensitive_title_terms
        self._confirm = confirm or self._default_confirm
        self._snapshot: DashboardSnapshot | None = None
        self._latest_analytics: object | None = None
        self._monitoring_health: object | None = None
        self._inference_status: object | None = None

        # Worker manager for background operations
        self._worker_manager = DashboardWorkerManager(self._data, self)
        self._worker_manager.on_snapshot_ready = self._on_snapshot_ready
        self._worker_manager.on_analytics_ready = self._on_analytics_ready
        self._worker_manager.on_timeline_ready = self._on_timeline_ready
        self._worker_manager.on_error = self._on_worker_error

        # Build UI
        self._build_ui()

        # Connect signals
        if self._intelligence is not None:
            self._intelligence.runtime_status_changed.connect(self._on_runtime_status)
            classification_completed = getattr(
                self._intelligence,
                "classification_completed",
                None,
            )
            if classification_completed is not None and hasattr(classification_completed, "connect"):
                classification_completed.connect(self._on_activity_updated)
            inference_status_changed = getattr(
                self._intelligence,
                "inference_status_changed",
                None,
            )
            if inference_status_changed is not None and hasattr(inference_status_changed, "connect"):
                inference_status_changed.connect(self._on_inference_status_changed)
            initial_inf = getattr(self._intelligence, "inference_status", None)
            if initial_inf is not None:
                self._inference_status = initial_inf
        if self._monitoring is not None:
            self._monitoring.monitoring_changed.connect(self._on_monitoring_changed)
            status_changed = getattr(self._monitoring, "status_changed", None)
            if status_changed is not None and hasattr(status_changed, "connect"):
                status_changed.connect(self._on_monitoring_status_changed)
            observation_saved = getattr(self._monitoring, "observation_saved", None)
            if observation_saved is not None and hasattr(observation_saved, "connect"):
                observation_saved.connect(self._on_activity_updated)
            initial_health = getattr(self._monitoring, "health_snapshot", None)
            if callable(initial_health):
                self._monitoring_health = initial_health()

        # Initial load - synchronous for test reliability, async in production
        # Check if we're in test mode (offscreen platform)
        import os
        if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            # Synchronous load for tests
            today = self._today_provider()
            self._snapshot = self._data.snapshot(today)
            timeline = (
                self._data.timeline(today) if self._snapshot.today is not None else []
            )
            analytics = (
                self._data.get_analytics_for_date(today)
                if self._snapshot.today is not None
                else None
            )
            self._latest_analytics = analytics
            self._refresh_overview(today)
            self._refresh_activity(today, timeline=timeline, analytics=analytics)
            self._refresh_ai(analytics=analytics)
            self._refresh_memory()
            self._refresh_pet()
            self._refresh_privacy()
        else:
            # Async background load for production
            self.refresh()

    # ─── UI Construction ───

    def _build_ui(self) -> None:
        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Sidebar container (PAWS AI identity + nav + bottom monitoring/version)
        sidebar_container = QWidget(objectName="sidebarContainer")
        sidebar_container.setFixedWidth(236)
        sidebar_container.setStyleSheet(
            f"#sidebarContainer {{ "
            f"background-color: {_COMP_SIDEBAR}; "
            f"border-right: 1px solid {_COMP_BORDER}; "
            f"}}"
        )
        sb_layout = QVBoxLayout(sidebar_container)
        sb_layout.setContentsMargins(14, 18, 14, 14)
        sb_layout.setSpacing(12)

        brand_box = QVBoxLayout()
        brand_box.setSpacing(2)
        brand_title = QLabel("PAWS AI")
        brand_title.setStyleSheet(
            f"color: {_COMP_TEXT}; font-size: 16px; font-weight: 700; "
            f"letter-spacing: 0.5px; background: transparent;"
        )
        brand_sub = QLabel("Desktop Companion")
        brand_sub.setStyleSheet(
            f"color: {_COMP_MUTED}; font-size: 11px; background: transparent;"
        )
        brand_box.addWidget(brand_title)
        brand_box.addWidget(brand_sub)
        sb_layout.addLayout(brand_box)

        _NAV_ICONS = {
            "Overview": "◈",
            "Activity": "◷",
            "AI Insights": "✦",
            "Memory": "◫",
            "Pet Studio": "◎",
            "Privacy": "⛨",
        }
        self._sidebar = QListWidget(objectName="sidebar")
        self._sidebar.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for name in _SECTIONS:
            self._sidebar.addItem(name)
        sb_layout.addWidget(self._sidebar, 1)

        sb_footer = QVBoxLayout()
        sb_footer.setSpacing(6)
        self._sb_monitoring_pill = StatusIndicator("Monitoring Off", _COMP_MUTED)
        sb_footer.addWidget(self._sb_monitoring_pill)
        ver_label = QLabel("v1.0.0 · Local-first")
        ver_label.setStyleSheet(
            f"color: {_COMP_MUTED}; font-size: 10px; "
            f"padding-left: 4px; background: transparent;"
        )
        sb_footer.addWidget(ver_label)
        sb_layout.addLayout(sb_footer)

        layout.addWidget(sidebar_container)

        # Content stack
        self._stack = QStackedWidget()
        self._pages: dict[str, QWidget] = {}
        builders = {
            "Overview": self._build_overview,
            "Activity": self._build_activity,
            "AI Insights": self._build_ai,
            "Memory": self._build_memory,
            "Pet Studio": self._build_pet_studio,
            "Privacy": self._build_privacy,
        }
        for idx, name in enumerate(_SECTIONS):
            page = builders[name]()
            self._pages[name] = page
            self._stack.addWidget(page)
            # Stagger page entrance
            if hasattr(page, 'animate_entrance'):
                QTimer.singleShot(idx * _STAGGER_DELAY, page.animate_entrance)

        layout.addWidget(self._stack, 1)
        self._sidebar.currentRowChanged.connect(self._stack.setCurrentIndex)
        self._sidebar.setCurrentRow(0)

    # ─── Section: Overview ───

    def _build_overview(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setObjectName("overviewPage")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea#overviewPage { background: transparent; border: none; }")

        page = QWidget()
        page.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 24)
        layout.setSpacing(16)

        # 1. Command Center Header
        self._ov_header = SectionHeader(lambda: self.refresh())
        self._ov_refresh = self._ov_header.refresh_button
        layout.addWidget(self._ov_header)

        # 2. Four Primary Metric Cards
        metrics_row = QHBoxLayout()
        metrics_row.setSpacing(12)

        self._ov_productive = MetricCard(
            "Productive Time", "No data yet", "Focused work", _COMP_GREEN
        )
        self._ov_neutral = MetricCard(
            "Neutral Time", "No data yet", "Communication & admin", _COMP_CYAN
        )
        self._ov_idle = MetricCard(
            "Idle Time", "No data yet", "Away from keyboard", _COMP_AMBER
        )
        self._ov_active = MetricCard(
            "Total Monitored", "No data yet", "Active computer usage",
            _COMP_BLUE, show_sparkline=True
        )
        self._ov_active_spark = self._ov_active._sparkline

        for card in (self._ov_productive, self._ov_neutral, self._ov_idle, self._ov_active):
            metrics_row.addWidget(card, 1)
        layout.addLayout(metrics_row)

        # 3. Middle Row: Activity Timeline (left 65%) + Companion & Local AI Status (right 35%)
        mid_row = QHBoxLayout()
        mid_row.setSpacing(14)

        self._ov_timeline = ActivityTimeline()
        mid_row.addWidget(self._ov_timeline, 13)

        right_col = QVBoxLayout()
        right_col.setSpacing(12)

        # Current Activity & Companion Status Card
        status_card = PremiumCard(elevated=False, padding=16)
        sc_layout = status_card.body_layout()
        sc_title = QLabel("Current Activity & Companion")
        sc_title.setStyleSheet(
            f"color: {_COMP_TEXT}; font-size: 13px; font-weight: 600; "
            f"background: transparent; border: none;"
        )
        sc_layout.addWidget(sc_title)

        self._ov_monitoring = StatusIndicator("Off", _COMP_MUTED)
        self._ov_monitoring.set_value = lambda v: self._ov_monitoring.set_status(
            v, _COMP_GREEN if v == "On" else _COMP_MUTED
        )
        self._ov_pulse = QLabel("")
        self._ov_pulse.setVisible(False)
        self._ov_pet = StatusIndicator("Pet Hidden", _COMP_MUTED)
        self._ov_pet.set_value = lambda v: self._ov_pet.set_status(
            f"Pet {v}", _COMP_CYAN if v == "Visible" else _COMP_MUTED
        )

        pills_row = QHBoxLayout()
        pills_row.setSpacing(8)
        pills_row.addWidget(self._ov_monitoring)
        pills_row.addWidget(self._ov_pet)
        pills_row.addStretch(1)
        sc_layout.addLayout(pills_row)

        self._ov_current_activity = QLabel("Last observation: None recorded")
        self._ov_current_activity.setWordWrap(True)
        self._ov_current_activity.setStyleSheet(
            f"color: {_COMP_MUTED}; font-size: 12px; "
            f"background: transparent; border: none;"
        )
        sc_layout.addWidget(self._ov_current_activity)
        right_col.addWidget(status_card)

        # Compact Ollama ConnectionStatus Card
        self._ov_ai = ConnectionStatus(
            on_retry=lambda: self._intelligence.refresh_runtime() if self._intelligence else None
        )
        self._ov_ai.set_value = lambda _v: None
        right_col.addWidget(self._ov_ai)

        mid_row.addLayout(right_col, 7)
        layout.addLayout(mid_row)

        # 4. Bottom Row: AI Daily Summary InsightPanel
        self._ov_summary = InsightPanel()
        self._ov_summary.set_value = lambda _v: None
        layout.addWidget(self._ov_summary)

        layout.addStretch(1)
        scroll.setWidget(page)
        scroll.animate_entrance = lambda: None
        return scroll

    # ─── Section: Activity ───

    def _build_activity(self) -> QWidget:
        page = QWidget()
        page.setObjectName("activityPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(
            _SPACING_LG, _SPACING_LG, _SPACING_LG, _SPACING_LG
        )
        layout.setSpacing(_SPACING_MD)

        # Header
        header = QHBoxLayout()
        header.addWidget(_page_title("Activity"))
        header.addStretch(1)
        self._act_date_combo = QComboBox()
        self._act_date_combo.addItem("Today")
        self._act_date_combo.addItem("Yesterday")
        self._act_date_combo.addItem("Last 7 days")
        self._act_date_combo.addItem("Last 30 days")
        self._act_date_combo.setFixedWidth(160)
        self._act_date_combo.currentTextChanged.connect(self._refresh_activity)
        header.addWidget(self._act_date_combo)
        layout.addLayout(header)

        # Summary card with productivity breakdown
        self._act_summary_card = GlassCard("subtle")
        summary_layout = QHBoxLayout(self._act_summary_card)
        summary_layout.setContentsMargins(
            _SPACING_SM, _SPACING_SM, _SPACING_SM, _SPACING_SM
        )
        self._act_summary = QLabel("No observations recorded for today.")
        self._act_summary.setProperty("class", "secondary")
        summary_layout.addWidget(self._act_summary, 1)

        self._act_total_active = QLabel("0h 00m")
        self._act_total_active.setProperty("class", "value-sm")
        self._act_total_active.setStyleSheet(f"color: {_ACCENT_BLUE};")
        summary_layout.addWidget(self._act_total_active)

        self._act_total_idle = QLabel("0h 00m")
        self._act_total_idle.setProperty("class", "value-sm")
        self._act_total_idle.setStyleSheet(f"color: {_ACCENT_AMBER};")
        summary_layout.addWidget(self._act_total_idle)
        layout.addWidget(self._act_summary_card)

        # Productivity breakdown card
        self._act_productivity_card = GlassCard("elevated")
        prod_layout = QVBoxLayout(self._act_productivity_card)
        prod_layout.setContentsMargins(
            _SPACING_SM, _SPACING_SM, _SPACING_SM, _SPACING_SM
        )
        prod_layout.setSpacing(_SPACING_SM)
        prod_header = QHBoxLayout()
        prod_header.addWidget(QLabel("Productivity Breakdown"))
        prod_header.addStretch(1)
        prod_layout.addLayout(prod_header)

        prod_grid = QGridLayout()
        prod_grid.setSpacing(_SPACING_SM)
        self._act_productive = StatCard(
            "Productive", "0h 00m", "Focused work", "subtle", _ACCENT_GREEN, entrance_delay=0
        )
        self._act_unproductive = StatCard(
            "Unproductive", "0h 00m", "Entertainment/browsing",
            "subtle", _ACCENT_ROSE, entrance_delay=60
        )
        self._act_neutral = StatCard(
            "Neutral", "0h 00m", "Communication/admin", "subtle", _ACCENT_CYAN, entrance_delay=120
        )
        prod_grid.addWidget(self._act_productive, 0, 0)
        prod_grid.addWidget(self._act_unproductive, 0, 1)
        prod_grid.addWidget(self._act_neutral, 0, 2)
        prod_layout.addLayout(prod_grid)

        # Work sessions
        self._act_sessions_label = QLabel("Work Sessions: None yet")
        self._act_sessions_label.setProperty("class", "secondary")
        self._act_sessions_label.setWordWrap(True)
        prod_layout.addWidget(self._act_sessions_label)

        # Context switches
        self._act_switches_label = QLabel("Context Switches: 0")
        self._act_switches_label.setProperty("class", "secondary")
        prod_layout.addWidget(self._act_switches_label)

        # Distraction score
        self._act_distraction_label = QLabel("Distraction Score: 0.00")
        self._act_distraction_label.setProperty("class", "secondary")
        prod_layout.addWidget(self._act_distraction_label)

        layout.addWidget(self._act_productivity_card)

        # Charts row
        charts_layout = QHBoxLayout()
        charts_layout.setSpacing(_SPACING_LG)

        # Category chart
        cat_card = GlassCard("elevated")
        cat_layout = QVBoxLayout(cat_card)
        cat_layout.setContentsMargins(
            _SPACING_SM, _SPACING_SM, _SPACING_SM, _SPACING_SM
        )
        cat_layout.setSpacing(_SPACING_SM)
        cat_header = QHBoxLayout()
        cat_header.addWidget(QLabel("By Category"))
        cat_header.addStretch(1)
        cat_layout.addLayout(cat_header)
        self._act_category_chart = CategoryBarChart()
        self._act_category_chart.setMinimumHeight(220)
        cat_layout.addWidget(self._act_category_chart, 1)
        charts_layout.addWidget(cat_card, 1)

        # Daily chart
        daily_card = GlassCard("elevated")
        daily_layout = QVBoxLayout(daily_card)
        daily_layout.setContentsMargins(
            _SPACING_SM, _SPACING_SM, _SPACING_SM, _SPACING_SM
        )
        daily_layout.setSpacing(_SPACING_SM)
        daily_header = QHBoxLayout()
        daily_header.addWidget(QLabel("Daily Trend"))
        daily_header.addStretch(1)
        daily_layout.addLayout(daily_header)
        self._act_daily_chart = DailyUsageChart()
        self._act_daily_chart.setMinimumHeight(220)
        daily_layout.addWidget(self._act_daily_chart, 1)
        charts_layout.addWidget(daily_card, 1)

        layout.addLayout(charts_layout, 1)

        # Timeline table
        timeline_card = GlassCard("elevated")
        timeline_layout = QVBoxLayout(timeline_card)
        timeline_layout.setContentsMargins(
            _SPACING_SM, _SPACING_SM, _SPACING_SM, _SPACING_SM
        )
        timeline_layout.setSpacing(_SPACING_SM)
        tl_header = QHBoxLayout()
        tl_header.addWidget(QLabel("Timeline"))
        tl_header.addStretch(1)
        timeline_layout.addLayout(tl_header)

        self._act_timeline = QTableWidget(0, 4)
        self._act_timeline.setHorizontalHeaderLabels(["Time", "Category", "Duration", "State"])
        self._act_timeline.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._act_timeline.verticalHeader().setVisible(False)
        self._act_timeline.setAlternatingRowColors(True)
        self._act_timeline.setShowGrid(False)
        self._act_timeline.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        timeline_layout.addWidget(self._act_timeline, 1)
        layout.addWidget(timeline_card, 1)

        page.animate_entrance = lambda: None
        return page

    # ─── Section: AI Insights ───

    def _build_ai(self) -> QWidget:
        page = QWidget()
        page.setObjectName("aiPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(
            _SPACING_LG, _SPACING_LG, _SPACING_LG, _SPACING_LG
        )
        layout.setSpacing(_SPACING_MD)

        # Header with status and refresh
        header = QHBoxLayout()
        header.addWidget(_page_title("AI Insights"))
        header.addStretch(1)

        self._ai_status_badge = QLabel("● Not connected")
        self._ai_status_badge.setStyleSheet(f"color: {_TEXT_MUTED}; font-size: 13px;")
        header.addWidget(self._ai_status_badge)

        refresh = QPushButton("Check Ollama")
        refresh.setObjectName("primary")
        refresh.clicked.connect(self._check_ollama)
        header.addWidget(refresh)
        layout.addLayout(header)

        # Compatibility: _ai_list for existing tests
        self._ai_list = QListWidget(objectName="aiList")
        self._ai_list.setVisible(False)
        layout.addWidget(self._ai_list)

        # Status card
        self._ai_status_card = GlassCard("subtle")
        status_layout = QVBoxLayout(self._ai_status_card)
        status_layout.setContentsMargins(
            _SPACING_SM, _SPACING_SM, _SPACING_SM, _SPACING_SM
        )
        self._ai_status = QLabel("Ollama status not checked yet.")
        self._ai_status.setWordWrap(True)
        self._ai_status.setProperty("class", "secondary")
        status_layout.addWidget(self._ai_status)
        self._ai_inference_status = QLabel("")
        self._ai_inference_status.setWordWrap(True)
        self._ai_inference_status.setProperty("class", "muted")
        status_layout.addWidget(self._ai_inference_status)
        layout.addWidget(self._ai_status_card)

        # Accordion sections for recommendations
        self._ai_accordions: dict[str, GlassAccordion] = {}
        labels = {
            "achievements": ("Achievements", "✦", _ACCENT_GREEN),
            "potential_distractions": ("Potential Distractions", "⚠", _ACCENT_AMBER),
            "productivity_patterns": ("Productivity Patterns", "📊", _ACCENT_BLUE),
            "improvement_suggestions": ("Suggestions", "💡", _ACCENT_VIOLET),
            "priorities_for_tomorrow": ("Priorities for Tomorrow", "🎯", _ACCENT_ROSE),
        }

        for key, (title, icon, color) in labels.items():
            accordion = GlassAccordion(title, icon, color)
            accordion.setVisible(False)
            self._ai_accordions[key] = accordion
            layout.addWidget(accordion)

        layout.addStretch(1)
        page.animate_entrance = lambda: None
        return page

    # ─── Section: Memory ───

    def _build_memory(self) -> QWidget:
        page = QWidget()
        page.setObjectName("memoryPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(
            _SPACING_LG, _SPACING_LG, _SPACING_LG, _SPACING_LG
        )
        layout.setSpacing(_SPACING_MD)

        # Header
        header = QHBoxLayout()
        header.addWidget(_page_title("Memory"))
        header.addStretch(1)
        layout.addLayout(header)

        # Info card
        self._mem_info_card = GlassCard("subtle")
        info_layout = QHBoxLayout(self._mem_info_card)
        info_layout.setContentsMargins(
            _SPACING_SM, _SPACING_SM, _SPACING_SM, _SPACING_SM
        )
        self._mem_info = QLabel()
        self._mem_info.setWordWrap(True)
        self._mem_info.setProperty("class", "secondary")
        info_layout.addWidget(self._mem_info, 1)
        layout.addWidget(self._mem_info_card)

        # Data table
        table_card = GlassCard("elevated")
        table_layout = QVBoxLayout(table_card)
        table_layout.setContentsMargins(
            _SPACING_SM, _SPACING_SM, _SPACING_SM, _SPACING_SM
        )
        table_layout.setSpacing(_SPACING_SM)
        tbl_header = QHBoxLayout()
        tbl_header.addWidget(QLabel("Daily Summaries"))
        tbl_header.addStretch(1)
        table_layout.addLayout(tbl_header)

        self._mem_table = QTableWidget(0, 5)
        self._mem_table.setHorizontalHeaderLabels(["Date", "Active", "Idle", "AI Status", "Model"])
        self._mem_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._mem_table.verticalHeader().setVisible(False)
        self._mem_table.setAlternatingRowColors(True)
        self._mem_table.setShowGrid(False)
        self._mem_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table_layout.addWidget(self._mem_table, 1)
        layout.addWidget(table_card, 1)

        # Retention settings
        ret_card = GlassCard("elevated")
        ret_layout = QVBoxLayout(ret_card)
        ret_layout.setContentsMargins(
            _SPACING_SM, _SPACING_SM, _SPACING_SM, _SPACING_SM
        )
        ret_layout.setSpacing(_SPACING_SM)
        ret_layout.addWidget(QLabel("Retention Settings"))
        ret_layout.addWidget(_divider())

        # Detail retention
        detail_row = QHBoxLayout()
        detail_row.addWidget(QLabel("Detailed Observations"))
        detail_row.addStretch(1)
        self._ret_detail = QDoubleSpinBox()
        self._ret_detail.setRange(DETAIL_MIN_HOURS, DETAIL_MAX_HOURS)
        self._ret_detail.setSuffix(" hours")
        self._ret_detail.setFixedWidth(140)
        self._ret_detail.setValue(self._detail_retention_hours)
        detail_row.addWidget(self._ret_detail)
        ret_layout.addLayout(detail_row)

        # Summary retention
        summary_row = QHBoxLayout()
        summary_row.addWidget(QLabel("Daily Summaries"))
        summary_row.addStretch(1)
        self._ret_summary = QDoubleSpinBox()
        self._ret_summary.setRange(SUMMARY_MIN_DAYS, SUMMARY_MAX_DAYS)
        self._ret_summary.setSuffix(" days")
        self._ret_summary.setFixedWidth(140)
        self._ret_summary.setValue(self._summary_retention_days)
        summary_row.addWidget(self._ret_summary)
        ret_layout.addLayout(summary_row)

        # Save button
        self._ret_save = QPushButton("Save Retention Settings")
        self._ret_save.setObjectName("primary")
        self._ret_save.clicked.connect(self._save_retention)
        ret_layout.addWidget(self._ret_save, 0, Qt.AlignmentFlag.AlignLeft)

        self._ret_status = QLabel(
            "Changes apply after restart. Summaries are created before "
            "detailed observations are removed."
        )
        self._ret_status.setWordWrap(True)
        self._ret_status.setProperty("class", "muted")
        ret_layout.addWidget(self._ret_status)

        layout.addWidget(ret_card)

        # Danger zone
        danger_card = GlassCard("elevated")
        danger_card.setProperty("class", "glass-accent-rose")
        danger_layout = QVBoxLayout(danger_card)
        danger_layout.setContentsMargins(20, 18, 20, 18)
        danger_layout.setSpacing(12)
        danger_layout.addWidget(QLabel("Danger Zone"))
        danger_layout.addWidget(_divider())

        self._mem_delete_button = QPushButton("Delete Selected Day…")
        self._mem_delete_button.setObjectName("danger")
        self._mem_delete_button.clicked.connect(self._delete_selected_day)
        danger_layout.addWidget(self._mem_delete_button, 0, Qt.AlignmentFlag.AlignLeft)

        self._mem_status = QLabel("")
        self._mem_status.setProperty("class", "muted")
        danger_layout.addWidget(self._mem_status)
        layout.addWidget(danger_card)

        page.animate_entrance = lambda: None
        return page

    # ─── Section: Pet Studio ───

    def _build_pet_studio(self) -> QWidget:
        page = QWidget()
        page.setObjectName("petStudioPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(
            _SPACING_LG, _SPACING_LG, _SPACING_LG, _SPACING_LG
        )
        layout.setSpacing(_SPACING_MD)

        # Header
        header = QHBoxLayout()
        header.addWidget(_page_title("Pet Studio"))
        header.addStretch(1)
        self._pet_toggle = QPushButton("Show / Hide Pet")
        self._pet_toggle.clicked.connect(self._toggle_pet)
        header.addWidget(self._pet_toggle)
        layout.addLayout(header)

        # Note
        note = QLabel(
            "The 3D pet renders in its own always-on-top window so it stays "
            "independent of this dashboard."
        )
        note.setWordWrap(True)
        note.setProperty("class", "muted")
        layout.addWidget(note)

        # Personality selector
        personality_card = GlassCard("elevated")
        personality_layout = QVBoxLayout(personality_card)
        personality_layout.setContentsMargins(
            _SPACING_SM, _SPACING_SM, _SPACING_SM, _SPACING_SM
        )
        personality_layout.setSpacing(_SPACING_SM)
        personality_layout.addWidget(QLabel("Personality"))
        personality_layout.addWidget(_divider())

        self._pet_personality = QComboBox()
        for personality in Personality:
            self._pet_personality.addItem(personality.value.title(), personality)
        personality_layout.addWidget(self._pet_personality)
        layout.addWidget(personality_card)

        # Behavior toggles
        toggles_card = GlassCard("elevated")
        toggles_layout = QVBoxLayout(toggles_card)
        toggles_layout.setContentsMargins(
            _SPACING_SM, _SPACING_SM, _SPACING_SM, _SPACING_SM
        )
        toggles_layout.setSpacing(_SPACING_SM)
        toggles_layout.addWidget(QLabel("Behavior"))
        toggles_layout.addWidget(_divider())

        self._pet_autonomous = GlassSwitch("Autonomous movement")
        self._pet_cursor = GlassSwitch("Respond to cursor")
        self._pet_sleep = GlassSwitch("Allow sleeping")
        toggles_layout.addWidget(self._pet_autonomous)
        toggles_layout.addWidget(self._pet_cursor)
        toggles_layout.addWidget(self._pet_sleep)
        layout.addWidget(toggles_card)

        # Frequency sliders
        sliders_card = GlassCard("elevated")
        sliders_layout = QVBoxLayout(sliders_card)
        sliders_layout.setContentsMargins(
            _SPACING_SM, _SPACING_SM, _SPACING_SM, _SPACING_SM
        )
        sliders_layout.setSpacing(_SPACING_SM)
        sliders_layout.addWidget(QLabel("Frequency"))
        sliders_layout.addWidget(_divider())

        self._pet_animation = self._add_slider(sliders_layout, "Animation frequency")
        self._pet_movement = self._add_slider(sliders_layout, "Movement frequency")
        self._pet_interaction = self._add_slider(sliders_layout, "Interaction sensitivity")
        layout.addWidget(sliders_card)

        # Save
        self._pet_save_button = QPushButton("Save Pet Settings")
        self._pet_save_button.setObjectName("primary")
        self._pet_save_button.clicked.connect(self._save_pet_settings)
        layout.addWidget(self._pet_save_button, 0, Qt.AlignmentFlag.AlignLeft)

        self._pet_status = QLabel("")
        self._pet_status.setProperty("class", "muted")
        layout.addWidget(self._pet_status)
        layout.addStretch(1)

        page.animate_entrance = lambda: None
        return page

    def _add_slider(self, layout: QVBoxLayout, label: str) -> QSlider:
        row = QVBoxLayout()
        row.setSpacing(_SPACING_XS)
        label_widget = QLabel(label)
        label_widget.setProperty("class", "secondary")
        label_widget.setStyleSheet(f"font-size: 12px; color: {_TEXT_SECONDARY};")
        row.addWidget(label_widget)

        slider_row = QHBoxLayout()
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(0, 100)
        slider.setAccessibleName(label)
        value_label = QLabel("Off")
        value_label.setProperty("class", "caption")
        value_label.setStyleSheet(f"color: {_ACCENT_BLUE}; font-weight: 600; min-width: 40px;")
        slider.valueChanged.connect(
            lambda new_value, target=value_label: target.setText(
                "Off" if new_value == 0 else f"{new_value}%"
            )
        )
        slider_row.addWidget(slider, 1)
        slider_row.addWidget(value_label, 0)
        row.addLayout(slider_row)
        layout.addLayout(row)
        return slider

    # ─── Section: Privacy ───

    def _build_privacy(self) -> QWidget:
        page = QWidget()
        page.setObjectName("privacyPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(
            _SPACING_LG, _SPACING_LG, _SPACING_LG, _SPACING_LG
        )
        layout.setSpacing(_SPACING_MD)

        # Header
        header = QHBoxLayout()
        header.addWidget(_page_title("Privacy"))
        header.addStretch(1)
        layout.addLayout(header)

        # Monitoring toggle
        monitoring_card = GlassCard("elevated")
        monitoring_layout = QVBoxLayout(monitoring_card)
        monitoring_layout.setContentsMargins(
            _SPACING_SM, _SPACING_SM, _SPACING_SM, _SPACING_SM
        )
        monitoring_layout.setSpacing(_SPACING_SM)
        monitoring_layout.addWidget(QLabel("Local Activity Monitoring"))
        monitoring_layout.addWidget(_divider())

        desc = QLabel(
            "PAWS AI captures the foreground window, runs local OCR, and stores "
            "activity details on this computer for up to 24 hours. Sensitive windows "
            "are excluded. Nothing is sent off this computer."
        )
        desc.setWordWrap(True)
        desc.setProperty("class", "muted")
        monitoring_layout.addWidget(desc)

        self._priv_monitoring = GlassSwitch("Enable local activity monitoring")
        self._priv_monitoring.toggled.connect(self._on_monitoring_toggled)
        monitoring_layout.addWidget(self._priv_monitoring)

        self._priv_monitoring_status = QLabel("")
        self._priv_monitoring_status.setProperty("class", "muted")
        monitoring_layout.addWidget(self._priv_monitoring_status)
        layout.addWidget(monitoring_card)

        # Local AI toggle
        ai_card = GlassCard("elevated")
        ai_layout = QVBoxLayout(ai_card)
        ai_layout.setContentsMargins(
            _SPACING_SM, _SPACING_SM, _SPACING_SM, _SPACING_SM
        )
        ai_layout.setSpacing(_SPACING_SM)
        ai_layout.addWidget(QLabel("Local AI (Ollama)"))
        ai_layout.addWidget(_divider())

        ai_desc = QLabel(
            "Use local Ollama for activity summaries and insights. "
            "Your data never leaves this computer."
        )
        ai_desc.setWordWrap(True)
        ai_desc.setProperty("class", "muted")
        ai_layout.addWidget(ai_desc)

        self._priv_ai = GlassSwitch("Use local Ollama for summaries and insights")
        ai_layout.addWidget(self._priv_ai)

        save_ai = QPushButton("Save Local AI Settings")
        save_ai.setObjectName("primary")
        save_ai.clicked.connect(self._save_ai_settings)
        ai_layout.addWidget(save_ai, 0, Qt.AlignmentFlag.AlignLeft)

        self._priv_ai_status = QLabel("")
        self._priv_ai_status.setProperty("class", "muted")
        ai_layout.addWidget(self._priv_ai_status)
        layout.addWidget(ai_card)

        # Exclusions
        excl_card = GlassCard("elevated")
        excl_layout = QVBoxLayout(excl_card)
        excl_layout.setContentsMargins(
            _SPACING_SM, _SPACING_SM, _SPACING_SM, _SPACING_SM
        )
        excl_layout.setSpacing(_SPACING_SM)
        excl_layout.addWidget(QLabel("Exclusions"))
        excl_layout.addWidget(_divider())

        self._priv_exclusions = QLabel()
        self._priv_exclusions.setWordWrap(True)
        self._priv_exclusions.setProperty("class", "muted")
        excl_layout.addWidget(self._priv_exclusions)

        excl_note = QLabel(
            "Exclusions are set with PAWS_EXCLUDED_PROCESSES and "
            "PAWS_SENSITIVE_TITLE_TERMS environment variables and apply at launch."
        )
        excl_note.setWordWrap(True)
        excl_note.setProperty("class", "muted")
        excl_layout.addWidget(excl_note)
        layout.addWidget(excl_card)

        # Danger zone
        danger_card = GlassCard("elevated")
        danger_card.setProperty("class", "glass-accent-rose")
        danger_layout = QVBoxLayout(danger_card)
        danger_layout.setContentsMargins(
            _SPACING_SM, _SPACING_SM, _SPACING_SM, _SPACING_SM
        )
        danger_layout.setSpacing(_SPACING_SM)
        danger_layout.addWidget(QLabel("Danger Zone"))
        danger_layout.addWidget(_divider())

        danger_desc = QLabel(
            "This permanently deletes every stored activity observation and daily "
            "summary on this computer. This cannot be undone."
        )
        danger_desc.setWordWrap(True)
        danger_desc.setProperty("class", "muted")
        danger_layout.addWidget(danger_desc)

        self._delete_button = QPushButton("Delete All Local Activity Data…")
        self._delete_button.setObjectName("danger")
        self._delete_button.clicked.connect(self._delete_all_data)
        danger_layout.addWidget(self._delete_button, 0, Qt.AlignmentFlag.AlignLeft)

        self._priv_status = QLabel("")
        self._priv_status.setWordWrap(True)
        self._priv_status.setProperty("class", "muted")
        danger_layout.addWidget(self._priv_status)
        layout.addWidget(danger_card)

        # Collapsed diagnostics accordion (kept separate from productivity metrics)
        self._diag_accordion = GlassAccordion("System & Monitoring Diagnostics", _ACCENT_CYAN)
        self._diag_monitoring = QLabel("Monitoring: Inactive")
        self._diag_monitoring.setProperty("class", "muted")
        self._diag_ocr_worker = QLabel("OCR worker: stopped")
        self._diag_ocr_worker.setProperty("class", "muted")
        self._diag_latencies = QLabel("Latencies: capture 0 ms · OCR 0 ms · DB 0 ms")
        self._diag_latencies.setProperty("class", "muted")
        self._diag_queue = QLabel("OCR queue: depth 0 · dropped 0")
        self._diag_queue.setProperty("class", "muted")
        self._diag_ocr_errors = QLabel("OCR errors: timeouts 0 · crashes 0 · restarts 0")
        self._diag_ocr_errors.setProperty("class", "muted")
        self._diag_ai_provider = QLabel("AI provider: not checked")
        self._diag_ai_provider.setWordWrap(True)
        self._diag_ai_provider.setProperty("class", "muted")
        for lbl in (
            self._diag_monitoring,
            self._diag_ocr_worker,
            self._diag_latencies,
            self._diag_queue,
            self._diag_ocr_errors,
            self._diag_ai_provider,
        ):
            self._diag_accordion.content_layout.addWidget(lbl)
        self._diag_accordion.content_layout.addStretch(1)
        layout.addWidget(self._diag_accordion)

        layout.addStretch(1)
        page.animate_entrance = lambda: None
        return page

    # ─── Refresh Methods ───

    def refresh(self) -> None:
        """Start throttled background refresh. UI updates via Qt signals."""
        today = self._today_provider()
        self._worker_manager.refresh_snapshot(today)

    def _on_snapshot_ready(self, snapshot: DashboardSnapshot, today: date) -> None:
        """Callback when background snapshot, timeline, and analytics are ready."""
        self._snapshot = snapshot
        analytics = self._worker_manager.latest_analytics
        self._latest_analytics = analytics
        self._refresh_overview(today)
        self._refresh_activity(
            today,
            timeline=self._worker_manager.latest_timeline,
            analytics=analytics,
        )
        self._refresh_ai(analytics=analytics)
        self._refresh_memory()
        self._refresh_pet()
        self._refresh_privacy()

    def _on_analytics_ready(self, analytics, summary_date: date) -> None:
        """Callback when background analytics computation completes."""
        today = self._snapshot.today if self._snapshot else None
        if analytics is None or (today is not None and today.summary_date != summary_date):
            return
        self._apply_analytics_details(analytics)

    def _apply_analytics_details(self, analytics) -> None:
        if analytics.work_sessions:
            sessions_text = "Work Sessions: " + "; ".join(
                f"{ws.category} ({format_duration(ws.duration_seconds)})"
                for ws in analytics.work_sessions[:3]
            )
        else:
            sessions_text = "Work Sessions: None yet"
        self._act_sessions_label.setText(sessions_text)
        self._act_switches_label.setText(
            f"Context Switches: {len(analytics.context_switches)}"
        )
        self._act_distraction_label.setText(
            f"Distraction Score: {analytics.distraction_score:.2f}"
        )

    def _on_timeline_ready(
        self, timeline: list[tuple[str, str, float, bool]], summary_date: date
    ) -> None:
        """Callback when timeline data is ready."""
        # Update timeline table if this is the current day
        today = self._snapshot.today if self._snapshot else None
        if today and today.summary_date == summary_date:
            self._apply_timeline_rows(timeline)

    def _apply_timeline_rows(
        self,
        timeline: list[tuple[str, str, float, bool]],
    ) -> None:
        self._act_timeline.setRowCount(len(timeline))
        for row, (clock, category, seconds, is_idle) in enumerate(timeline):
            self._act_timeline.setItem(row, 0, QTableWidgetItem(clock))
            self._act_timeline.setItem(row, 1, QTableWidgetItem(category))
            self._act_timeline.setItem(row, 2, QTableWidgetItem(format_duration(seconds)))
            state_item = QTableWidgetItem("idle" if is_idle else "active")
            state_item.setForeground(QColor(_ACCENT_AMBER if is_idle else _ACCENT_GREEN))
            self._act_timeline.setItem(row, 3, state_item)

    def _on_worker_error(self, error: str) -> None:
        """Handle worker errors."""
        # Log error, could show in status bar
        import logging
        logging.getLogger(__name__).warning("Dashboard worker error: %s", error)

    def _refresh_overview(self, today: date) -> None:
        snapshot = self._snapshot
        assert snapshot is not None

        monitoring_on = bool(self._monitoring is not None and self._monitoring.is_enabled)
        self._ov_header.update_state(today, monitoring_on)
        self._sb_monitoring_pill.set_status(
            "Monitoring Active" if monitoring_on else "Monitoring Off",
            _COMP_GREEN if monitoring_on else _COMP_MUTED,
        )
        self._ov_monitoring.set_value("On" if monitoring_on else "Off")
        self._ov_pulse.setVisible(monitoring_on)

        pet_visible = bool(self._pet is not None and self._pet.isVisible())
        self._ov_pet.set_value("Visible" if pet_visible else "Hidden")

        if snapshot.today is None:
            self._ov_productive.set_value("No data yet")
            self._ov_productive.set_delta(None)
            self._ov_neutral.set_value("No data yet")
            self._ov_idle.set_value("No data yet")
            self._ov_active.set_value("No data yet")
            self._ov_active_spark.set_data([])
            self._ov_timeline.update_data({}, 0)
            self._ov_current_activity.setText(
                f"Monitoring is {'active' if monitoring_on else 'paused'}. "
                f"No observations recorded today."
            )
        else:
            day = snapshot.today
            self._ov_productive.set_value(format_duration(day.productive_seconds))
            if len(snapshot.recent_days) >= 2 and snapshot.recent_days[1].productive_seconds > 0:
                prev = snapshot.recent_days[1].productive_seconds
                pct = ((day.productive_seconds - prev) / prev) * 100.0
                sign = "+" if pct >= 0 else ""
                self._ov_productive.set_delta(f"{sign}{pct:.0f}% vs prev", positive=pct >= 0)
            else:
                self._ov_productive.set_delta(None)

            self._ov_neutral.set_value(format_duration(day.neutral_seconds))
            self._ov_idle.set_value(format_duration(day.idle_seconds))
            self._ov_active.set_value(format_duration(day.active_seconds))
            spark_data = [d.active_seconds / 3600 for d in snapshot.recent_days[:7]]
            self._ov_active_spark.set_data(list(reversed(spark_data)))
            self._ov_timeline.update_data(day.category_seconds, len(day.work_sessions))

            top_cat = (
                max(day.category_seconds.items(), key=lambda kv: kv[1])[0]
                if day.category_seconds
                else "None"
            )
            self._ov_current_activity.setText(
                f"Top recorded category: {top_cat} · "
                f"{snapshot.detail_observation_count} detail observations"
            )

        # Ollama ConnectionStatus
        status = self._intelligence.runtime_status if self._intelligence else None
        model_name = self._intelligence_store.load().model_name if self._intelligence_store else ""
        if status is None:
            self._ov_ai.update_status(
                available=False, model_name=model_name, error="Local AI not initialized."
            )
        else:
            self._ov_ai.update_status(
                available=status.available,
                version=status.version,
                model_name=model_name,
                error=status.error,
            )

        # AI Daily Summary InsightPanel
        latest = snapshot.recent_days[0] if snapshot.recent_days else None
        if latest is None:
            self._ov_summary.update_summary(
                summary_date=None, status="none", patterns=[], distractions=[], recommendations=[]
            )
        else:
            recs = (
                latest.recommendations.get("improvement_suggestions", [])
                or latest.recommendations.get("priorities_for_tomorrow", [])
            )
            self._ov_summary.update_summary(
                summary_date=latest.summary_date.isoformat(),
                status=latest.ai_status,
                patterns=latest.recommendations.get("productivity_patterns", []),
                distractions=latest.recommendations.get("potential_distractions", []),
                recommendations=recs,
            )

    def _ai_summary_line(self) -> str:
        status = self._intelligence.runtime_status if self._intelligence else None
        if status is None:
            return "Not connected"
        if not status.available:
            return "Ollama unavailable"
        return "Ollama " + (status.version or "running")

    def _refresh_activity(
        self,
        today: date,
        *,
        timeline: list[tuple[str, str, float, bool]] | None = None,
        analytics=None,
    ) -> None:
        snapshot = self._snapshot
        assert snapshot is not None
        day = snapshot.today

        if day is None:
            self._act_summary.setText(
                "No summary for today yet. Summaries are created at daily maintenance."
            )
            self._act_total_active.setText("0h 00m")
            self._act_total_idle.setText("0h 00m")
            self._act_productive.set_value("0h 00m")
            self._act_unproductive.set_value("0h 00m")
            self._act_neutral.set_value("0h 00m")
            self._act_category_chart.set_data({})
            self._act_daily_chart.set_data([])
            self._act_timeline.setRowCount(0)
            self._act_sessions_label.setText("Work Sessions: None yet")
            self._act_switches_label.setText("Context Switches: 0")
            self._act_distraction_label.setText("Distraction Score: 0.00")
            return

        self._act_summary.setText(
            f"Activity breakdown for {today.isoformat()}"
        )
        self._act_total_active.setText(format_duration(day.active_seconds))
        self._act_total_idle.setText(format_duration(day.idle_seconds))

        # Use analytics for productivity breakdown
        self._act_productive.set_value(format_duration(day.productive_seconds))
        self._act_unproductive.set_value(format_duration(day.unproductive_seconds))
        self._act_neutral.set_value(format_duration(day.neutral_seconds))

        categories = day.category_seconds if day else {}
        self._act_category_chart.set_data(categories)

        daily_points = [
            (item.summary_date.strftime("%m-%d"), item.active_seconds)
            for item in reversed(snapshot.recent_days)
        ]
        recent_dates = {item.summary_date for item in snapshot.recent_days}
        if day.summary_date not in recent_dates:
            daily_points.append((day.summary_date.strftime("%m-%d"), day.active_seconds))
        self._act_daily_chart.set_data(daily_points)

        # Render pre-fetched timeline/analytics without blocking the GUI thread.
        self._apply_timeline_rows(timeline if timeline is not None else [])
        if analytics is not None:
            self._apply_analytics_details(analytics)
        else:
            self._act_sessions_label.setText("Work Sessions: None yet")
            self._act_switches_label.setText("Context Switches: 0")
            self._act_distraction_label.setText("Distraction Score: 0.00")

    def _refresh_ai(self, *, analytics=None) -> None:
        snapshot = self._snapshot
        assert snapshot is not None
        status = self._intelligence.runtime_status if self._intelligence else None

        if status is None:
            self._ai_status.setText("Local AI service is not connected in this session.")
            self._ai_status_badge.setText("● Not connected")
            self._ai_status_badge.setStyleSheet(f"color: {_TEXT_MUTED};")
        elif not status.available:
            self._ai_status.setText(f"Ollama is not reachable: {status.error or 'unknown error'}")
            self._ai_status_badge.setText("● Unavailable")
            self._ai_status_badge.setStyleSheet(f"color: {_ACCENT_ROSE};")
        else:
            models = ", ".join(model.name for model in status.models) or "none installed"
            self._ai_status.setText(f"Ollama {status.version} · models: {models}")
            self._ai_status_badge.setText("● Connected")
            self._ai_status_badge.setStyleSheet(f"color: {_ACCENT_GREEN};")

        inf_status = self._inference_status
        if inf_status is None and self._intelligence is not None:
            inf_status = getattr(self._intelligence, "inference_status", None)
        if inf_status is not None and hasattr(inf_status, "reason"):
            self._ai_inference_status.setText(
                f"Classification AI ({inf_status.state}): {inf_status.reason}"
            )
        else:
            self._ai_inference_status.setText("")

        # Sync _ai_list for test compatibility
        self._ai_list.clear()
        day = snapshot.today
        if day is None:
            self._ai_list.addItem(
                "No summary yet. Recommendations appear after a daily summary runs."
            )
        elif getattr(day, "source", "summary") == "live":
            self._ai_list.addItem(
                "Live activity tracked today. Daily AI recommendations run after the day completes."
            )
        else:
            self._ai_list.addItem(
                "Summary status: " + day.ai_status
                + (" · model " + day.model_name if day.model_name else "")
            )
            labels = {
                "achievements": "Achievements",
                "potential_distractions": "Potential distractions",
                "productivity_patterns": "Patterns",
                "improvement_suggestions": "Suggestions",
                "priorities_for_tomorrow": "Priorities for tomorrow",
            }
            for key, heading in labels.items():
                items = day.recommendations.get(key, [])
                if not items:
                    continue
                self._ai_list.addItem(f"— {heading}")
                for text in items:
                    self._ai_list.addItem(f"   {text}")

        # Update accordions with pre-fetched analytics data (no GUI-thread DB reads)
        day = snapshot.today
        if analytics is None:
            analytics = self._latest_analytics

        if day is None:
            for accordion in self._ai_accordions.values():
                accordion.setVisible(False)
            return

        labels = {
            "achievements": "Achievements",
            "potential_distractions": "Potential distractions",
            "productivity_patterns": "Patterns",
            "improvement_suggestions": "Suggestions",
            "priorities_for_tomorrow": "Priorities for tomorrow",
        }

        for key, accordion in self._ai_accordions.items():
            items = day.recommendations.get(key, [])
            if not items:
                accordion.setVisible(False)
                continue

            accordion.setVisible(True)
            # Clear existing
            while accordion.content_layout.count():
                child = accordion.content_layout.takeAt(0)
                if child.widget():
                    child.widget().deleteLater()

            # Add AI recommendations
            for text in items:
                item_label = QLabel(text)
                item_label.setWordWrap(True)
                item_label.setStyleSheet(
                    f"color: {_TEXT_PRIMARY}; "
                    f"font-size: 13px; "
                    f"padding: 8px 12px; "
                    f"background: rgba(255,255,255,0.03); "
                    f"border-radius: 8px; "
                    f"border-left: 3px solid {accordion._accent_color};"
                )
                accordion.content_layout.addWidget(item_label)

            # Add analytics-based insights
            if analytics is not None and key == "productivity_patterns":
                self._add_analytics_insights(accordion, analytics)
            elif analytics is not None and key == "potential_distractions":
                self._add_distraction_insights(accordion, analytics)

            accordion.content_layout.addStretch(1)

    def _add_analytics_insights(self, accordion, analytics) -> None:
        """Add analytics-based productivity pattern insights."""
        insights = []

        if analytics.work_sessions:
            total_focus = sum(ws.duration_seconds for ws in analytics.work_sessions)
            insights.append(
                f"Total focused time: {format_duration(total_focus)} "
                f"across {len(analytics.work_sessions)} sessions"
            )

        if analytics.peak_productive_hour is not None:
            insights.append(f"Peak productivity around {analytics.peak_productive_hour}:00")

        if analytics.category_durations:
            top_cat = max(analytics.category_durations.items(), key=lambda x: x[1])
            pct = top_cat[1] / max(1, analytics.total_active_seconds) * 100
            insights.append(
                f"Primary activity: {top_cat[0]} ({pct:.0f}% of active time)"
            )

        if analytics.productivity_trend > 0.1:
            insights.append("Productivity trending up vs recent days")
        elif analytics.productivity_trend < -0.1:
            insights.append("Productivity trending down vs recent days")

        for insight in insights:
            item_label = QLabel(insight)
            item_label.setWordWrap(True)
            item_label.setStyleSheet(
                f"color: {_TEXT_SECONDARY}; "
                f"font-size: 12px; "
                f"padding: 6px 10px; "
                f"background: rgba(255,255,255,0.02); "
                f"border-radius: 6px; "
                f"border-left: 2px solid {_ACCENT_BLUE};"
            )
            accordion.content_layout.addWidget(item_label)

    def _add_distraction_insights(self, accordion, analytics) -> None:
        """Add analytics-based distraction insights."""
        insights = []

        if analytics.unproductive_seconds > 1800:
            insights.append(
                f"Entertainment/browsing: {format_duration(analytics.unproductive_seconds)}"
            )

        if analytics.context_switch_count > 15:
            insights.append(
                f"High context switching: {analytics.context_switch_count} app transitions"
            )

        if analytics.idle_periods:
            long_idle = [ip for ip in analytics.idle_periods if ip.duration_seconds > 600]
            if long_idle:
                insights.append(f"{len(long_idle)} extended breaks (>10 min)")

        if analytics.distraction_score > 0.5:
            insights.append("Distraction score elevated — consider focus blocks")

        for insight in insights:
            item_label = QLabel(insight)
            item_label.setWordWrap(True)
            item_label.setStyleSheet(
                f"color: {_TEXT_SECONDARY}; "
                f"font-size: 12px; "
                f"padding: 6px 10px; "
                f"background: rgba(255,255,255,0.02); "
                f"border-radius: 6px; "
                f"border-left: 2px solid {_ACCENT_AMBER};"
            )
            accordion.content_layout.addWidget(item_label)

    def _refresh_memory(self) -> None:
        snapshot = self._snapshot
        assert snapshot is not None

        self._mem_info.setText(
            f"Detailed observations kept: {snapshot.detail_observation_count} "
            f"(retained {self._detail_retention_hours:g} h). "
            f"Daily summaries kept for {self._summary_retention_days:g} days."
        )

        days: list[DaySnapshot] = snapshot.recent_days
        self._mem_table.setRowCount(len(days))
        for row, day in enumerate(days):
            self._mem_table.setItem(row, 0, QTableWidgetItem(day.summary_date.isoformat()))
            self._mem_table.setItem(row, 1, QTableWidgetItem(format_duration(day.active_seconds)))
            self._mem_table.setItem(row, 2, QTableWidgetItem(format_duration(day.idle_seconds)))

            status_item = QTableWidgetItem(day.ai_status)
            if day.ai_status == "completed":
                status_item.setForeground(QColor(_ACCENT_GREEN))
            elif day.ai_status == "failed":
                status_item.setForeground(QColor(_ACCENT_ROSE))
            elif day.ai_status == "pending":
                status_item.setForeground(QColor(_ACCENT_AMBER))
            self._mem_table.setItem(row, 3, status_item)

            model_item = QTableWidgetItem(day.model_name or "—")
            model_item.setForeground(QColor(_TEXT_MUTED))
            self._mem_table.setItem(row, 4, model_item)

    def _refresh_pet(self) -> None:
        if self._preferences_store is None:
            self._pet_status.setText("Pet preferences are not available in this session.")
            return

        prefs = self._preferences_store.load()
        if not hasattr(self, "_pet_personality"):
            return

        self._pet_personality.setCurrentIndex(
            max(0, self._pet_personality.findData(prefs.personality))
        )
        self._pet_autonomous.setChecked(prefs.autonomous_behavior_enabled)
        self._pet_cursor.setChecked(prefs.cursor_interaction_enabled)
        self._pet_sleep.setChecked(prefs.sleep_enabled)
        self._pet_animation.setValue(prefs.animation_frequency)
        self._pet_movement.setValue(prefs.movement_frequency)
        self._pet_interaction.setValue(prefs.interaction_sensitivity)

    def _refresh_privacy(self) -> None:
        # Monitoring
        self._priv_monitoring.blockSignals(True)
        self._priv_monitoring.setChecked(self._monitoring_on())
        self._priv_monitoring.blockSignals(False)
        self._priv_monitoring_status.setText(
            "Monitoring active" if self._monitoring_on() else "Monitoring inactive"
        )
        self._priv_monitoring_status.setStyleSheet(
            f"color: {_ACCENT_GREEN if self._monitoring_on() else _TEXT_MUTED};"
        )

        # AI
        if self._intelligence_store is not None:
            ai = self._intelligence_store.load()
            self._priv_ai.blockSignals(True)
            self._priv_ai.setChecked(ai.local_ai_enabled)
            self._priv_ai.blockSignals(False)
        else:
            self._priv_ai.setEnabled(False)

        # Exclusions
        excluded = ", ".join(self._excluded_processes) or "none configured"
        terms = ", ".join(self._sensitive_title_terms) or "none configured"
        self._priv_exclusions.setText(
            "Excluded applications: " + excluded + "\n"
            "Sensitive title terms: " + terms
        )
        self._refresh_diagnostics()

    def _refresh_diagnostics(self) -> None:
        health = self._monitoring_health
        if health is None:
            active = self._monitoring_on()
            self._diag_monitoring.setText(
                f"Monitoring: {'active' if active else 'inactive'}"
            )
            self._diag_ocr_worker.setText("OCR worker: stopped")
            self._diag_latencies.setText("Latencies: capture 0 ms · OCR 0 ms · DB 0 ms")
            self._diag_queue.setText("OCR queue: depth 0 · dropped 0")
            self._diag_ocr_errors.setText("OCR errors: timeouts 0 · crashes 0 · restarts 0")
        else:
            self._diag_monitoring.setText(
                f"Monitoring: {'active' if health.enabled else 'inactive'} ({health.state})"
                f" · observations {health.observation_count}"
            )
            pid_text = f" (PID {health.ocr_worker_pid})" if health.ocr_worker_pid else ""
            self._diag_ocr_worker.setText(
                f"OCR worker: {health.ocr_worker_state}{pid_text}"
            )
            self._diag_latencies.setText(
                f"Latencies: capture {health.last_capture_ms:.1f} ms · "
                f"OCR {health.last_ocr_ms:.1f} ms · "
                f"DB {health.last_db_write_ms:.1f} ms"
            )
            self._diag_queue.setText(
                f"OCR queue: depth {health.ocr_queue_depth} · dropped {health.ocr_dropped_frames}"
            )
            self._diag_ocr_errors.setText(
                f"OCR errors: timeouts {health.ocr_timeout_count} · "
                f"crashes {health.ocr_crash_count} · restarts {health.ocr_restart_count}"
                f" · last {health.last_error_category}"
            )

        status = self._intelligence.runtime_status if self._intelligence else None
        inf = self._inference_status
        if inf is None and self._intelligence is not None:
            inf = getattr(self._intelligence, "inference_status", None)
        if status is None:
            provider_text = "not connected"
        elif status.available:
            provider_text = f"Ollama {status.version or 'running'}"
        else:
            provider_text = f"unavailable ({status.error or 'unknown'})"
        if inf is not None and hasattr(inf, "state"):
            self._diag_ai_provider.setText(
                f"AI provider: {provider_text} · inference {inf.state}: {inf.reason}"
            )
        else:
            self._diag_ai_provider.setText(f"AI provider: {provider_text}")

    # ─── Helpers ───

    def _default_confirm(self, title: str, text: str) -> bool:
        answer = QMessageBox.question(
            self,
            title,
            text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _monitoring_on(self) -> bool:
        return bool(self._monitoring is not None and self._monitoring.is_enabled)

    # ─── Actions ───

    def _on_runtime_status(self, _status: object) -> None:
        self._refresh_ai()
        self._refresh_overview(self._today_provider())
        self._refresh_diagnostics()

    def _on_inference_status_changed(self, status: object) -> None:
        self._inference_status = status
        if self._snapshot is not None:
            self._refresh_ai(analytics=self._latest_analytics)
        self._refresh_diagnostics()

    def _on_monitoring_status_changed(self, health: object) -> None:
        self._monitoring_health = health
        self._refresh_diagnostics()

    def _on_activity_updated(self, *_args: object) -> None:
        # Coalesced, throttled background refresh; zero DB reads on the GUI thread.
        self.refresh()

    def _on_monitoring_changed(self, enabled: bool) -> None:
        # Update lightweight in-memory status indicators immediately (no DB access).
        today = self._today_provider()
        self._ov_header.update_state(today, enabled)
        self._sb_monitoring_pill.set_status(
            "Monitoring Active" if enabled else "Monitoring Off",
            _COMP_GREEN if enabled else _COMP_MUTED,
        )
        self._ov_monitoring.set_value("On" if enabled else "Off")
        self._ov_pulse.setVisible(enabled)
        self._priv_monitoring.blockSignals(True)
        self._priv_monitoring.setChecked(enabled)
        self._priv_monitoring.blockSignals(False)
        self._priv_monitoring_status.setText(
            "Monitoring active" if enabled else "Monitoring inactive"
        )
        self._priv_monitoring_status.setStyleSheet(
            f"color: {_ACCENT_GREEN if enabled else _TEXT_MUTED};"
        )
        self.refresh()

    def _check_ollama(self) -> None:
        if self._intelligence is None:
            self._ai_status.setText("Local AI service is not connected in this session.")
            return
        self._ai_status.setText("Checking Ollama…")
        self._intelligence.refresh_runtime()

    def _toggle_pet(self) -> None:
        if self._pet is None:
            self._pet_status.setText("The pet is not running in this session.")
            return
        self._pet.setVisible(not self._pet.isVisible())
        self.refresh()

    def _save_pet_settings(self) -> None:
        if self._preferences_store is None or not hasattr(self, "_pet_animation"):
            self._pet_status.setText("Pet preferences are not available in this session.")
            return

        self._preferences_store.load()
        personality_value = self._pet_personality.currentData()
        try:
            personality = Personality(getattr(personality_value, "value", personality_value))
        except ValueError:
            self._pet_status.setText("Choose a valid personality before saving.")
            return

        updated = PetPreferences(
            personality=personality,
            autonomous_behavior_enabled=self._pet_autonomous.isChecked(),
            cursor_interaction_enabled=self._pet_cursor.isChecked(),
            animation_frequency=self._pet_animation.value(),
            movement_frequency=self._pet_movement.value(),
            sleep_enabled=self._pet_sleep.isChecked(),
            interaction_sensitivity=self._pet_interaction.value(),
        )

        try:
            self._preferences_store.save(updated)
        except OSError:
            self._pet_status.setText("Pet settings could not be saved.")
            return

        if self._pet is not None:
            self._pet.apply_preferences(updated)

        self._pet_status.setText("Pet settings saved.")
        self._pet_status.setStyleSheet(f"color: {_ACCENT_GREEN};")

    def _on_monitoring_toggled(self, checked: bool) -> None:
        if self._monitoring is None:
            self._priv_monitoring_status.setText("Monitoring not available in this session.")
            self._priv_monitoring.blockSignals(True)
            self._priv_monitoring.setChecked(False)
            self._priv_monitoring.blockSignals(False)
            return

        if checked == self._monitoring_on():
            return

        if checked:
            confirmed = self._confirm(
                "Enable Local Monitoring",
                "PAWS AI will capture the foreground window, run local OCR, and store "
                "activity details on this computer for up to 24 hours. Sensitive windows "
                "are excluded. Nothing is sent off this computer. Turn it on?",
            )
            if not confirmed:
                self._priv_monitoring.blockSignals(True)
                self._priv_monitoring.setChecked(False)
                self._priv_monitoring.blockSignals(False)
                return

        try:
            self._monitoring.set_enabled(checked)
        except RuntimeError as error:
            self._priv_monitoring_status.setText(str(error))
            self._priv_monitoring.blockSignals(True)
            self._priv_monitoring.setChecked(self._monitoring_on())
            self._priv_monitoring.blockSignals(False)
            return

        self._priv_monitoring_status.setText(
            "Monitoring enabled" if checked else "Monitoring disabled"
        )
        self._priv_monitoring_status.setStyleSheet(
            f"color: {_ACCENT_GREEN if checked else _TEXT_MUTED};"
        )

    def _save_ai_settings(self) -> None:
        if self._intelligence_store is None or self._intelligence is None:
            self._priv_ai_status.setText("Local AI settings not available in this session.")
            return

        current = self._intelligence_store.load()
        updated = LocalAISettings(
            local_ai_enabled=self._priv_ai.isChecked(),
            model_name=current.model_name,
            inference_interval_seconds=current.inference_interval_seconds,
            confidence_threshold=current.confidence_threshold,
            ocr_classification_enabled=current.ocr_classification_enabled,
            activity_insights_enabled=current.activity_insights_enabled,
        )

        try:
            self._intelligence_store.save(updated)
        except OSError:
            self._priv_ai_status.setText("Local AI settings could not be saved.")
            return

        self._intelligence.update_preferences(updated)
        self._priv_ai_status.setText("Local AI settings saved.")
        self._priv_ai_status.setStyleSheet(f"color: {_ACCENT_GREEN};")

    def _save_retention(self) -> None:
        if self._retention_store is None:
            self._ret_status.setText("Retention settings not available in this session.")
            return

        try:
            updated = RetentionSettings(
                detail_retention_hours=self._ret_detail.value(),
                summary_retention_days=self._ret_summary.value(),
            )
        except ValueError as error:
            self._ret_status.setText(str(error))
            return

        try:
            self._retention_store.save(updated)
        except OSError:
            self._ret_status.setText("Retention settings could not be saved.")
            return

        self._ret_status.setText("Saved. Changes apply after restart.")
        self._ret_status.setStyleSheet(f"color: {_ACCENT_GREEN};")

    def _delete_selected_day(self) -> None:
        row = self._mem_table.currentRow()
        if row < 0 or self._snapshot is None or row >= len(self._snapshot.recent_days):
            self._mem_status.setText("Select a day in the table first.")
            return

        day = self._snapshot.recent_days[row].summary_date
        confirmed = self._confirm(
            "Delete Day",
            f"Permanently delete all stored observations and the summary for {day.isoformat()}? "
            "This cannot be undone.",
        )

        if not confirmed:
            self._mem_status.setText("Deletion cancelled. No data was removed.")
            return

        counts = self._data.delete_day(day)
        self._mem_status.setText(
            f"Deleted {day.isoformat()}: {counts['observations']} observations, "
            f"{counts['summaries']} summary."
        )
        self._mem_status.setStyleSheet(f"color: {_ACCENT_GREEN};")
        self.refresh()

    def _delete_all_data(self) -> None:
        confirmed = self._confirm(
            "Delete Local Activity Data",
            "This permanently deletes every stored activity observation and daily "
            "summary on this computer. This cannot be undone. Continue?",
        )

        if not confirmed:
            self._priv_status.setText("Deletion cancelled. No data was removed.")
            return

        counts = self._data.delete_all_local_data()
        self._priv_status.setText(
            f"Deleted {counts['observations']} observations and {counts['summaries']} summaries."
        )
        self._priv_status.setStyleSheet(f"color: {_ACCENT_GREEN};")
        self.refresh()

    def closeEvent(self, event) -> None:  # noqa: N802
        """Clean up worker manager on close."""
        if hasattr(self, '_worker_manager'):
            self._worker_manager.shutdown()
        super().closeEvent(event)
