from PySide6.QtCore import Qt
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from paws_ai.dashboard.themes import DARK_THEME, LIGHT_THEME, build_stylesheet
from paws_ai.pet.preferences import Personality, PetPreferences


class PetSettingsDialog(QDialog):
    def __init__(
        self,
        preferences: PetPreferences,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Pet settings")
        self.setMinimumWidth(360)

        form = QFormLayout()
        form.setSpacing(10)
        self.personality = QComboBox(self)
        for personality in Personality:
            self.personality.addItem(
                personality.value.title(),
                personality.value,
            )
        self.personality.setCurrentIndex(self.personality.findData(preferences.personality.value))
        form.addRow("Personality", self.personality)

        self.pet_enabled = QCheckBox("Show 3D desktop pet on startup", self)
        self.pet_enabled.setChecked(preferences.pet_enabled)
        form.addRow("Desktop pet", self.pet_enabled)

        self.autonomous_behavior = QCheckBox("Move and choose idle behaviors", self)
        self.autonomous_behavior.setChecked(preferences.autonomous_behavior_enabled)
        form.addRow("Autonomous behavior", self.autonomous_behavior)

        self.cursor_interaction = QCheckBox("Watch and react to the cursor", self)
        self.cursor_interaction.setChecked(preferences.cursor_interaction_enabled)
        form.addRow("Cursor interaction", self.cursor_interaction)

        self.animation_frequency = self._add_slider(
            form,
            "Animation frequency",
            preferences.animation_frequency,
        )
        self.movement_frequency = self._add_slider(
            form,
            "Movement frequency",
            preferences.movement_frequency,
        )

        self.sleep_behavior = QCheckBox("Allow sleeping", self)
        self.sleep_behavior.setChecked(preferences.sleep_enabled)
        form.addRow("Sleep behavior", self.sleep_behavior)

        self.interaction_sensitivity = self._add_slider(
            form,
            "Interaction sensitivity",
            preferences.interaction_sensitivity,
        )

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        save_button = buttons.button(QDialogButtonBox.StandardButton.Save)
        if save_button is not None:
            save_button.setObjectName("primaryButton")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        layout.addLayout(form)
        layout.addWidget(buttons)

        if parent is None:
            palette = DARK_THEME if self._is_dark_system() else LIGHT_THEME
            self.setStyleSheet(build_stylesheet(palette))

    @staticmethod
    def _is_dark_system() -> bool:
        app = QApplication.instance()
        if not isinstance(app, QApplication):
            return False
        style_hints = getattr(app, "styleHints", None)
        if callable(style_hints):
            scheme_fn = getattr(style_hints(), "colorScheme", None)
            if callable(scheme_fn):
                scheme = scheme_fn()
                if scheme == Qt.ColorScheme.Dark:
                    return True
                if scheme == Qt.ColorScheme.Light:
                    return False
        window_color = app.palette().color(QPalette.ColorRole.Window)
        return bool(window_color.lightness() < 128)

    def preferences(self) -> PetPreferences:
        return PetPreferences(
            personality=Personality(str(self.personality.currentData())),
            autonomous_behavior_enabled=self.autonomous_behavior.isChecked(),
            cursor_interaction_enabled=self.cursor_interaction.isChecked(),
            animation_frequency=self.animation_frequency.value(),
            movement_frequency=self.movement_frequency.value(),
            sleep_enabled=self.sleep_behavior.isChecked(),
            interaction_sensitivity=self.interaction_sensitivity.value(),
            pet_enabled=self.pet_enabled.isChecked(),
        )

    def _add_slider(
        self,
        form: QFormLayout,
        label: str,
        value: int,
    ) -> QSlider:
        slider = QSlider(Qt.Orientation.Horizontal, self)
        slider.setRange(0, 100)
        slider.setValue(value)
        slider.setAccessibleName(label)
        value_label = QLabel(self._format_value(value), self)
        slider.valueChanged.connect(
            lambda new_value, target=value_label: target.setText(self._format_value(new_value))
        )
        control = QWidget(self)
        row = QHBoxLayout(control)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(slider, 1)
        row.addWidget(value_label)
        form.addRow(label, control)
        return slider

    @staticmethod
    def _format_value(value: int) -> str:
        return "Off" if value == 0 else f"{value}%"
