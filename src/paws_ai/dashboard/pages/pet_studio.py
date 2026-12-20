"""Pet Studio page: 3D pet visibility, placement guidance, and behavior settings."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from paws_ai.dashboard.components import SurfaceCard
from paws_ai.pet.preferences import Personality, PetPreferences


class PetStudioPage(QScrollArea):
    """Controls the non-intrusive transparent 3D desktop companion."""

    save_requested = Signal()
    toggle_visibility_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.Shape.NoFrame)

        content = QWidget(self)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 4, 4, 12)
        layout.setSpacing(16)

        row = QHBoxLayout()
        row.setSpacing(16)

        prefs_card = SurfaceCard(content, padding=20)
        prefs_card.add_header(
            "3D Companion Behavior",
            "Preferences apply immediately to the live transparent pet window.",
        )

        form = QFormLayout()
        form.setSpacing(12)
        self.pet_personality = QComboBox(prefs_card)
        for personality in Personality:
            self.pet_personality.addItem(personality.value.title(), personality)
        form.addRow("Personality", self.pet_personality)

        self.pet_enabled = QCheckBox("Show 3D desktop pet on startup", prefs_card)
        self.pet_autonomous = QCheckBox("Autonomous movement & idle animations", prefs_card)
        self.pet_cursor = QCheckBox("React to cursor hover & clicks", prefs_card)
        self.pet_sleep = QCheckBox("Allow sleep state when idle", prefs_card)
        form.addRow("", self.pet_enabled)
        form.addRow("", self.pet_autonomous)
        form.addRow("", self.pet_cursor)
        form.addRow("", self.pet_sleep)
        prefs_card.body_layout.addLayout(form)

        action_row = QHBoxLayout()
        self.pet_save_button = QPushButton("Save Pet Preferences", prefs_card)
        self.pet_save_button.setObjectName("primaryButton")
        self.pet_save_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pet_save_button.clicked.connect(self.save_requested.emit)
        self.pet_visibility_btn = QPushButton("Show / Hide 3D Pet", prefs_card)
        self.pet_visibility_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pet_visibility_btn.clicked.connect(self.toggle_visibility_requested.emit)
        action_row.addWidget(self.pet_save_button)
        action_row.addWidget(self.pet_visibility_btn)
        action_row.addStretch(1)
        prefs_card.body_layout.addLayout(action_row)

        self.pet_status = QLabel("Adjust behavior and click Save to update your pet.", prefs_card)
        self.pet_status.setObjectName("bodyText")
        prefs_card.body_layout.addWidget(self.pet_status)
        prefs_card.body_layout.addStretch(1)

        guide_card = SurfaceCard(content, padding=20)
        guide_card.add_header("Placement & Interaction", "Designed to stay out of your way")
        tips = (
            "• Drag the 3D pet anywhere on your desktop to reposition it away from work.",
            "• Double-click or use the tray menu to toggle visibility at any time.",
            "• The pet reacts gently to focus streaks and extended breaks without reading "
            "window contents or OCR text.",
            "• Use the global hotkey (default Ctrl+Alt+P) for instant hide/show.",
        )
        for tip in tips:
            lbl = QLabel(tip, guide_card)
            lbl.setWordWrap(True)
            lbl.setObjectName("bodyText")
            guide_card.body_layout.addWidget(lbl)
        guide_card.body_layout.addStretch(1)

        row.addWidget(prefs_card, 3)
        row.addWidget(guide_card, 2)
        layout.addLayout(row)
        layout.addStretch(1)
        self.setWidget(content)

    def load_preferences(self, prefs: PetPreferences) -> None:
        index = self.pet_personality.findData(prefs.personality)
        if index >= 0:
            self.pet_personality.setCurrentIndex(index)
        self.pet_enabled.setChecked(prefs.pet_enabled)
        self.pet_autonomous.setChecked(prefs.autonomous_behavior_enabled)
        self.pet_cursor.setChecked(prefs.cursor_interaction_enabled)
        self.pet_sleep.setChecked(prefs.sleep_enabled)

    def current_preferences(self) -> PetPreferences:
        raw = self.pet_personality.currentData()
        if isinstance(raw, Personality):
            personality = raw
        elif isinstance(raw, str):
            try:
                personality = Personality(raw)
            except ValueError:
                personality = Personality.PLAYFUL
        else:
            personality = Personality.PLAYFUL
        return PetPreferences(
            personality=personality,
            autonomous_behavior_enabled=self.pet_autonomous.isChecked(),
            cursor_interaction_enabled=self.pet_cursor.isChecked(),
            sleep_enabled=self.pet_sleep.isChecked(),
            pet_enabled=self.pet_enabled.isChecked(),
        )
