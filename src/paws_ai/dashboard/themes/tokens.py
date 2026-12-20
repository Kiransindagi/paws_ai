"""Unified design tokens and stylesheet builder for the PAWS AI dashboard."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Spacing:
    xs: int = 4
    sm: int = 8
    md: int = 16
    lg: int = 24
    xl: int = 32


@dataclass(frozen=True)
class Radius:
    sm: int = 10
    md: int = 16
    lg: int = 24
    pill: int = 999


@dataclass(frozen=True)
class Typography:
    family: str = "Segoe UI"
    hero_display: int = 28
    section_title: int = 22
    card_title: int = 13
    metric_value: int = 22
    body: int = 10
    caption: int = 9


SPACING = Spacing()
RADIUS = Radius()
TYPOGRAPHY = Typography()


@dataclass(frozen=True)
class ThemePalette:
    """Authoritative color tokens for one dashboard theme."""

    name: str
    bg_canvas: str
    bg_surface: str
    bg_surface_muted: str
    bg_dark_card: str
    bg_dark_card_pill: str
    border_subtle: str
    border_strong: str
    text_primary: str
    text_secondary: str
    text_muted: str
    text_on_dark: str
    text_on_dark_muted: str
    accent_primary: str
    accent_primary_text: str
    semantic_productive: str
    semantic_neutral: str
    semantic_unproductive: str
    semantic_warning: str
    bar_inactive: str
    bar_active: str
    bar_productive: str
    bar_unproductive: str
    hero_bg_top: str
    hero_bg_bottom: str


def build_stylesheet(p: ThemePalette) -> str:
    """Generate the single cohesive Qt stylesheet for the dashboard."""
    return f"""
QMainWindow, QDialog, QMessageBox, QWidget#root {{
    background-color: {p.bg_canvas};
    color: {p.text_primary};
    font-family: "{TYPOGRAPHY.family}", "Inter", sans-serif;
    font-size: 13px;
}}

QLabel {{
    color: {p.text_primary};
    background: transparent;
}}

QLabel#cardTitle {{
    color: {p.text_primary};
    font-size: 13px;
    font-weight: 700;
}}

QLabel#cardSubtitle {{
    color: {p.text_muted};
    font-size: 11px;
}}

QLabel#mutedText {{
    color: {p.text_muted};
    font-size: 11px;
}}

QLabel#bodyText {{
    color: {p.text_secondary};
    font-size: 12px;
}}

QLabel#metricTitle {{
    color: {p.text_muted};
    font-size: 10px;
    font-weight: 600;
}}

QLabel#metricValue {{
    color: {p.text_primary};
    font-size: 17px;
    font-weight: 700;
}}

QLabel#metricSub {{
    color: {p.text_secondary};
    font-size: 10px;
}}

QLabel#greetingPrefix {{
    color: {p.text_muted};
    font-size: 24px;
    font-weight: 400;
}}

QLabel#greetingBold {{
    color: {p.text_primary};
    font-size: 24px;
    font-weight: 700;
}}

QLabel#headerSubtitle {{
    color: {p.text_secondary};
    font-size: 12px;
}}

QLabel#brandTitle {{
    color: {p.text_primary};
    font-size: 14px;
    font-weight: 800;
}}

QLabel#brandTag {{
    color: {p.text_muted};
    font-size: 10px;
}}

QLabel#brandMark {{
    background-color: {p.accent_primary};
    color: {p.accent_primary_text};
    border-radius: 17px;
    font-size: 15px;
    font-weight: 800;
}}

QLabel#statusPillLabel {{
    color: {p.text_primary};
    font-size: 11px;
    font-weight: 600;
}}

QLabel#statusBadge {{
    background-color: {p.bg_surface_muted};
    color: {p.text_primary};
    border: 1px solid {p.border_subtle};
    border-radius: 12px;
    padding: 4px 12px;
    font-size: 12px;
    font-weight: 700;
}}

QLabel#trendTotal {{
    color: {p.text_primary};
    font-size: 17px;
    font-weight: 700;
}}

QPushButton#accordionToggle {{
    background-color: transparent;
    color: {p.text_primary};
    border: none;
    text-align: left;
    padding: 4px 2px;
    font-size: 13px;
    font-weight: 700;
}}

QPushButton#accordionToggle:hover {{
    color: {p.text_secondary};
}}

QScrollArea {{
    background-color: transparent;
    border: none;
}}

QScrollArea > QWidget > QWidget {{
    background-color: transparent;
}}

QFrame#surfaceCard {{
    background-color: {p.bg_surface};
    border: 1px solid {p.border_subtle};
    border-radius: {RADIUS.lg}px;
}}

QFrame#mutedCard {{
    background-color: {p.bg_surface_muted};
    border: 1px solid {p.border_subtle};
    border-radius: {RADIUS.md}px;
}}

QFrame#darkCard {{
    background-color: {p.bg_dark_card};
    border: 1px solid {p.bg_dark_card_pill};
    border-radius: {RADIUS.lg}px;
}}

QFrame#heroCard {{
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 1,
        stop: 0 {p.hero_bg_top},
        stop: 1 {p.hero_bg_bottom}
    );
    border: 1px solid {p.bg_dark_card_pill};
    border-radius: {RADIUS.lg}px;
}}

QFrame#navRail {{
    background-color: {p.bg_surface};
    border: 1px solid {p.border_subtle};
    border-radius: {RADIUS.lg}px;
}}

QFrame#headerCapsule {{
    background-color: {p.bg_surface};
    border: 1px solid {p.border_subtle};
    border-radius: 22px;
}}

QFrame#statusPill {{
    background-color: {p.bg_surface_muted};
    border: 1px solid {p.border_subtle};
    border-radius: 14px;
}}

QFrame#metricTile {{
    background-color: {p.bg_surface};
    border: 1px solid {p.border_subtle};
    border-radius: {RADIUS.md}px;
}}

QFrame#heroSubPill {{
    background-color: rgba(255, 255, 255, 0.12);
    border: 1px solid rgba(255, 255, 255, 0.16);
    border-radius: 16px;
}}

QListWidget#sidebar {{
    background-color: transparent;
    border: none;
    outline: none;
    padding: 0px;
}}

QListWidget#sidebar::item {{
    color: {p.text_secondary};
    padding: 10px 14px;
    margin: 3px 0px;
    border-radius: 16px;
    font-size: 13px;
    font-weight: 500;
}}

QListWidget#sidebar::item:hover {{
    background-color: {p.bg_surface_muted};
    color: {p.text_primary};
}}

QListWidget#sidebar::item:selected {{
    background-color: {p.accent_primary};
    color: {p.accent_primary_text};
    font-weight: 600;
}}

QListWidget#aiList {{
    background-color: {p.bg_surface_muted};
    border: 1px solid {p.border_subtle};
    border-radius: {RADIUS.md}px;
    padding: 8px;
    outline: none;
    color: {p.text_primary};
}}

QListWidget#aiList::item {{
    background-color: {p.bg_surface};
    border: 1px solid {p.border_subtle};
    border-radius: 12px;
    padding: 10px 12px;
    margin: 4px 0px;
    color: {p.text_primary};
}}

QPushButton {{
    background-color: {p.bg_surface};
    color: {p.text_primary};
    border: 1px solid {p.border_strong};
    border-radius: 16px;
    padding: 7px 14px;
    font-size: 12px;
    font-weight: 600;
}}

QPushButton:hover {{
    background-color: {p.bg_surface_muted};
}}

QPushButton:pressed {{
    background-color: {p.border_subtle};
}}

QPushButton:disabled {{
    color: {p.text_muted};
    border-color: {p.border_subtle};
}}

QPushButton#primaryButton {{
    background-color: {p.accent_primary};
    color: {p.accent_primary_text};
    border: 1px solid {p.accent_primary};
    border-radius: 16px;
    padding: 8px 16px;
    font-size: 12px;
    font-weight: 600;
}}

QPushButton#primaryButton:hover {{
    background-color: {p.text_secondary};
    border-color: {p.text_secondary};
}}

QPushButton#dangerButton {{
    background-color: {p.bg_surface};
    color: {p.semantic_unproductive};
    border: 1px solid {p.semantic_unproductive};
    border-radius: 16px;
    padding: 8px 16px;
    font-size: 12px;
    font-weight: 600;
}}

QPushButton#dangerButton:hover {{
    background-color: {p.semantic_unproductive};
    color: #FFFFFF;
}}

QPushButton#iconCircle {{
    background-color: {p.bg_surface};
    color: {p.text_primary};
    border: 1px solid {p.border_subtle};
    border-radius: 18px;
    padding: 0px;
    font-size: 13px;
    font-weight: 600;
}}

QPushButton#iconCircle:hover {{
    background-color: {p.bg_surface_muted};
}}

QPushButton#iconCircleDark {{
    background-color: {p.accent_primary};
    color: {p.accent_primary_text};
    border: none;
    border-radius: 18px;
    padding: 0px;
    font-size: 14px;
    font-weight: 700;
}}

QPushButton#linkButton {{
    background-color: transparent;
    color: {p.text_secondary};
    border: none;
    padding: 2px 6px;
    font-size: 12px;
    font-weight: 600;
}}

QPushButton#linkButton:hover {{
    color: {p.text_primary};
}}

QLineEdit, QComboBox, QDoubleSpinBox, QSpinBox {{
    background-color: {p.bg_surface};
    color: {p.text_primary};
    border: 1px solid {p.border_strong};
    border-radius: 12px;
    padding: 7px 12px;
    font-size: 12px;
}}

QSpinBox, QDoubleSpinBox {{
    padding-right: 26px;
}}

QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus {{
    border: 1px solid {p.accent_primary};
    background-color: {p.bg_surface};
}}

QLineEdit:disabled, QComboBox:disabled, QDoubleSpinBox:disabled, QSpinBox:disabled {{
    background-color: {p.bg_canvas};
    color: {p.text_muted};
    border: 1px solid {p.border_subtle};
}}

QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 24px;
    border: none;
    background: transparent;
}}

QComboBox::down-arrow {{
    width: 0px;
    height: 0px;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid {p.text_secondary};
    margin-right: 6px;
}}

QComboBox::down-arrow:disabled {{
    border-top-color: {p.text_muted};
}}

QSpinBox::up-button, QDoubleSpinBox::up-button {{
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 22px;
    border: none;
    background: transparent;
    margin-top: 3px;
    margin-right: 4px;
}}

QSpinBox::down-button, QDoubleSpinBox::down-button {{
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 22px;
    border: none;
    background: transparent;
    margin-bottom: 3px;
    margin-right: 4px;
}}

QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
    width: 0px;
    height: 0px;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-bottom: 5px solid {p.text_secondary};
}}

QSpinBox::up-arrow:hover, QDoubleSpinBox::up-arrow:hover {{
    border-bottom-color: {p.text_primary};
}}

QSpinBox::up-arrow:disabled, QDoubleSpinBox::up-arrow:disabled {{
    border-bottom-color: {p.text_muted};
}}

QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
    width: 0px;
    height: 0px;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid {p.text_secondary};
}}

QSpinBox::down-arrow:hover, QDoubleSpinBox::down-arrow:hover {{
    border-top-color: {p.text_primary};
}}

QSpinBox::down-arrow:disabled, QDoubleSpinBox::down-arrow:disabled {{
    border-top-color: {p.text_muted};
}}

QComboBox QAbstractItemView {{
    background-color: {p.bg_surface};
    color: {p.text_primary};
    border: 1px solid {p.border_subtle};
    selection-background-color: {p.accent_primary};
    selection-color: {p.accent_primary_text};
}}

QCheckBox {{
    spacing: 8px;
    color: {p.text_primary};
    font-size: 13px;
    background: transparent;
}}

QCheckBox:disabled {{
    color: {p.text_muted};
}}

QCheckBox::indicator {{
    width: 18px;
    height: 18px;
    border-radius: 6px;
    border: 1.5px solid {p.border_strong};
    background-color: {p.bg_surface};
}}

QCheckBox::indicator:hover {{
    border-color: {p.accent_primary};
}}

QCheckBox::indicator:checked {{
    background-color: {p.semantic_productive};
    border: 1.5px solid {p.semantic_productive};
}}

QCheckBox::indicator:disabled {{
    background-color: {p.bg_canvas};
    border-color: {p.border_subtle};
}}

QTableWidget {{
    background-color: {p.bg_surface};
    alternate-background-color: {p.bg_surface_muted};
    color: {p.text_primary};
    border: 1px solid {p.border_subtle};
    border-radius: {RADIUS.md}px;
    gridline-color: {p.border_subtle};
    selection-background-color: {p.bg_surface_muted};
    selection-color: {p.text_primary};
}}

QTableWidget::item {{
    padding: 8px 10px;
    border-bottom: 1px solid {p.border_subtle};
}}

QHeaderView::section {{
    background-color: {p.bg_surface_muted};
    color: {p.text_secondary};
    font-size: 11px;
    font-weight: 600;
    padding: 8px 10px;
    border: none;
    border-bottom: 1px solid {p.border_subtle};
}}

QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 4px 2px;
}}

QScrollBar::handle:vertical {{
    background: {p.border_strong};
    border-radius: 4px;
    min-height: 24px;
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}

QScrollBar:horizontal {{
    background: transparent;
    height: 8px;
    margin: 2px 4px;
}}

QScrollBar::handle:horizontal {{
    background: {p.border_strong};
    border-radius: 4px;
    min-width: 24px;
}}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
}}
"""
