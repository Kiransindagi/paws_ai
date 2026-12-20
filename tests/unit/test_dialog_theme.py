"""Unit and UI checks verifying dialog theme contrast and control styling."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QDialogButtonBox

from paws_ai.dashboard.data import DashboardData
from paws_ai.dashboard.themes import DARK_THEME, LIGHT_THEME, build_stylesheet
from paws_ai.dashboard.window import DashboardWindow
from paws_ai.intelligence.providers.ollama import RuntimeStatus
from paws_ai.intelligence.settings import LocalAISettings
from paws_ai.intelligence.settings_dialog import LocalAISettingsDialog
from paws_ai.pet.preferences import PetPreferences
from paws_ai.pet.settings_dialog import PetSettingsDialog
from paws_ai.storage.database import ActivityStore


class DialogThemeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_stylesheets_explicitly_style_dialogs_disabled_controls_and_arrows(self) -> None:
        for palette in (LIGHT_THEME, DARK_THEME):
            qss = build_stylesheet(palette)
            self.assertIn("QMainWindow, QDialog, QMessageBox, QWidget#root", qss)
            self.assertIn(f"background-color: {palette.bg_canvas};", qss)
            self.assertIn(f"color: {palette.text_primary};", qss)
            self.assertIn("QLineEdit:disabled, QComboBox:disabled", qss)
            self.assertIn("QCheckBox:disabled", qss)
            self.assertIn("QComboBox::down-arrow", qss)
            self.assertIn("QSpinBox::up-arrow, QDoubleSpinBox::up-arrow", qss)
            self.assertIn("QSpinBox::down-arrow, QDoubleSpinBox::down-arrow", qss)
            self.assertIn(f"background-color: {palette.semantic_productive};", qss)

    def test_ai_settings_dialog_standalone_and_parented_themes(self) -> None:
        prefs = LocalAISettings()
        status = RuntimeStatus(available=False, error="offline")

        standalone = LocalAISettingsDialog(prefs, status, parent=None)
        try:
            self.assertIn("QDialog", standalone.styleSheet())
            self.assertEqual(standalone.api_key_status.objectName(), "mutedText")
            self.assertEqual(standalone.connection_status.objectName(), "bodyText")
            self.assertEqual(standalone.runtime_status.objectName(), "bodyText")
            button_box = standalone.findChild(QDialogButtonBox)
            assert button_box is not None
            save_btn = button_box.button(QDialogButtonBox.StandardButton.Save)
            assert save_btn is not None
            self.assertEqual(save_btn.objectName(), "primaryButton")
        finally:
            standalone.close()

        with tempfile.TemporaryDirectory() as tmp:
            store = ActivityStore(Path(tmp) / "activity.sqlite3")
            store.initialize()
            win = DashboardWindow(DashboardData(store), confirm=lambda _t, _m: True)
            try:
                for theme_name in ("light", "dark"):
                    win.set_theme(theme_name)
                    dlg = LocalAISettingsDialog(prefs, status, parent=win)
                    try:
                        # Parented dialog inherits DashboardWindow stylesheet cleanly.
                        self.assertEqual(dlg.styleSheet(), "")
                        self.assertIn("QDialog", win.styleSheet())
                    finally:
                        dlg.close()
            finally:
                win.close()

    def test_pet_settings_dialog_standalone_has_theme_and_primary_save(self) -> None:
        dlg = PetSettingsDialog(PetPreferences(), parent=None)
        try:
            self.assertIn("QDialog", dlg.styleSheet())
            button_box = dlg.findChild(QDialogButtonBox)
            assert button_box is not None
            save_btn = button_box.button(QDialogButtonBox.StandardButton.Save)
            assert save_btn is not None
            self.assertEqual(save_btn.objectName(), "primaryButton")
        finally:
            dlg.close()


if __name__ == "__main__":
    unittest.main()
