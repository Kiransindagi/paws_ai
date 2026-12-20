import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from paws_ai.pet.preferences import (
    Personality,
    PetPreferences,
)
from paws_ai.pet.preferences_store import PetPreferencesStore
from paws_ai.pet.settings_dialog import PetSettingsDialog


class PetPreferencesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.application = QApplication.instance() or QApplication([])

    def test_settings_persist_all_preferences_across_store_instances(self) -> None:
        preferences = PetPreferences(
            personality=Personality.PLAYFUL,
            autonomous_behavior_enabled=False,
            cursor_interaction_enabled=False,
            animation_frequency=33,
            movement_frequency=72,
            sleep_enabled=False,
            interaction_sensitivity=48,
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pet-settings.ini"
            first = PetPreferencesStore(
                QSettings(str(path), QSettings.Format.IniFormat)
            )
            first.save(preferences)

            second = PetPreferencesStore(
                QSettings(str(path), QSettings.Format.IniFormat)
            )

            self.assertEqual(second.load(), preferences)

    def test_invalid_frequency_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            PetPreferences(animation_frequency=101)

    def test_settings_dialog_round_trips_user_choices(self) -> None:
        dialog = PetSettingsDialog(PetPreferences())
        dialog.personality.setCurrentIndex(
            dialog.personality.findData(Personality.CALM)
        )
        dialog.autonomous_behavior.setChecked(False)
        dialog.cursor_interaction.setChecked(False)
        dialog.animation_frequency.setValue(25)
        dialog.movement_frequency.setValue(40)
        dialog.sleep_behavior.setChecked(False)
        dialog.interaction_sensitivity.setValue(60)

        self.assertEqual(
            dialog.preferences(),
            PetPreferences(
                personality=Personality.CALM,
                autonomous_behavior_enabled=False,
                cursor_interaction_enabled=False,
                animation_frequency=25,
                movement_frequency=40,
                sleep_enabled=False,
                interaction_sensitivity=60,
            ),
        )
        dialog.close()


if __name__ == "__main__":
    unittest.main()
