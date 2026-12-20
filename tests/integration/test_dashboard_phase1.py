import os
import tempfile
import unittest
from datetime import UTC, date, datetime
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from paws_ai.dashboard.data import DashboardData
from paws_ai.dashboard.window import DashboardWindow
from paws_ai.intelligence.summaries.builder import build_daily_summary
from paws_ai.pet.preferences import Personality, PetPreferences
from paws_ai.pet.preferences_store import PetPreferencesStore
from paws_ai.storage.database import ActivityStore

TODAY = date(2026, 12, 16)


class _RecordingPet:
    """Stands in for PetWidget: records preferences it was asked to apply."""

    def __init__(self) -> None:
        self.applied: list[PetPreferences] = []
        self._visible = False

    def isVisible(self) -> bool:
        return self._visible

    def setVisible(self, visible: bool) -> None:
        self._visible = visible

    def apply_preferences(self, preferences: PetPreferences) -> None:
        self.applied.append(preferences)


class DashboardPhase1Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "activity.sqlite3"
        self.store = ActivityStore(self.db_path)
        self.store.initialize()
        self.data = DashboardData(self.store)
        self.ini = QSettings(str(Path(self._tmp.name) / "prefs.ini"), QSettings.Format.IniFormat)
        self.pref_store = PetPreferencesStore(self.ini)
        self.windows: list[DashboardWindow] = []

    def tearDown(self) -> None:
        for window in self.windows:
            window.close()
        self._tmp.cleanup()

    def _window(self, *, confirm=lambda t, x: True, pet=None) -> DashboardWindow:
        window = DashboardWindow(
            self.data,
            today_provider=lambda: TODAY,
            pet=pet,
            preferences_store=self.pref_store,
            confirm=confirm,
        )
        self.windows.append(window)
        return window

    def _seed_summary(self, ai_status: str = "generated") -> None:
        base = build_daily_summary(TODAY, [], datetime(2026, 12, 16, 23, 0, tzinfo=UTC))
        self.store.commit_daily_summary(
            type(base)(
                summary_date=base.summary_date,
                generated_at=base.generated_at,
                total_active_usage_seconds=3600.0,
                total_idle_seconds=0.0,
                category_durations_seconds={"coding": 3600.0},
                observation_count=0,
                payload=dict(
                    base.payload,
                    total_active_computer_usage_seconds=3600.0,
                    category_durations_seconds={"coding": 3600.0},
                    ai_summary_status=ai_status,
                    improvement_suggestions=["Take a short break"],
                ),
            )
        )

    # AI Insights -------------------------------------------------------

    def test_ai_list_uses_the_named_glass_style(self) -> None:
        window = self._window()
        self.assertEqual(window._ai_list.objectName(), "aiList")
        self.assertIn("#aiList", window.styleSheet())
        window.close()

    def test_ai_list_shows_real_summary_text_when_present(self) -> None:
        self._seed_summary()
        window = self._window()
        texts = [window._ai_list.item(i).text() for i in range(window._ai_list.count())]
        self.assertTrue(any("Take a short break" in text for text in texts))

    # Pet Studio --------------------------------------------------------

    def test_pet_studio_saves_real_preferences_and_applies_them_to_the_live_pet(self) -> None:
        pet = _RecordingPet()
        window = self._window(pet=pet)
        index = window._pet_personality.findData(Personality.CALM)
        window._pet_personality.setCurrentIndex(index)
        window._pet_autonomous.setChecked(False)
        window._pet_cursor.setChecked(False)
        window._pet_sleep.setChecked(False)

        window._pet_save_button.click()

        saved = self.pref_store.load()
        self.assertEqual(saved.personality, Personality.CALM)
        self.assertFalse(saved.autonomous_behavior_enabled)
        self.assertFalse(saved.cursor_interaction_enabled)
        self.assertFalse(saved.sleep_enabled)
        self.assertEqual(len(pet.applied), 1, "live pet did not receive the new preferences")
        self.assertEqual(pet.applied[0].personality, Personality.CALM)
        self.assertIn("saved", window._pet_status.text().lower())

    def test_pet_studio_reflects_stored_preferences_on_open(self) -> None:
        self.pref_store.save(PetPreferences(personality=Personality.PLAYFUL, sleep_enabled=False))
        window = self._window(pet=_RecordingPet())
        self.assertEqual(window._pet_personality.currentData(), Personality.PLAYFUL)
        self.assertFalse(window._pet_sleep.isChecked())

    # Privacy deletion through the real button ------------------------

    def test_delete_button_cancelled_keeps_stored_data(self) -> None:
        self._seed_summary()
        window = self._window(confirm=lambda t, x: False)
        window._delete_button.click()
        self.assertIsNotNone(self.store.get_summary(TODAY))
        self.assertIn("No data was removed", window._priv_status.text())

    def test_delete_button_confirmed_removes_data(self) -> None:
        self._seed_summary()
        window = self._window(confirm=lambda t, x: True)
        window._delete_button.click()
        self.assertIsNone(self.store.get_summary(TODAY))
        self.assertIn("Deleted", window._priv_status.text())

    def test_delete_asks_for_confirmation_before_removing_anything(self) -> None:
        self._seed_summary()
        asked: list[str] = []

        def confirm(title: str, text: str) -> bool:
            asked.append(title)
            return False

        window = self._window(confirm=confirm)
        window._delete_button.click()
        self.assertEqual(len(asked), 1)
        self.assertIsNotNone(self.store.get_summary(TODAY))

    # Memory per-day deletion through the real button -----------------

    def test_memory_delete_cancelled_keeps_the_selected_day(self) -> None:
        self._seed_summary()
        window = self._window(confirm=lambda t, x: False)
        window._mem_table.selectRow(0)
        window._mem_table.setCurrentCell(0, 0)
        window._mem_delete_button.click()
        self.assertIsNotNone(self.store.get_summary(TODAY))
        self.assertIn("cancelled", window._mem_status.text().lower())

    def test_memory_delete_confirmed_removes_only_the_selected_day(self) -> None:
        self._seed_summary()
        window = self._window(confirm=lambda t, x: True)
        window._mem_table.setCurrentCell(0, 0)
        window._mem_delete_button.click()
        self.assertIsNone(self.store.get_summary(TODAY))
        self.assertIn("Deleted", window._mem_status.text())

    def test_memory_delete_without_selection_does_nothing(self) -> None:
        self._seed_summary()
        window = self._window(confirm=lambda t, x: True)
        window._mem_table.setCurrentCell(-1, -1)
        window._mem_delete_button.click()
        self.assertIsNotNone(self.store.get_summary(TODAY))
        self.assertIn("Select a day", window._mem_status.text())

    # Window lifecycle --------------------------------------------------

    def test_reopening_the_same_window_does_not_duplicate_it(self) -> None:
        window = self._window()
        before_ids = {id(w) for w in self.app.topLevelWidgets() if isinstance(w, DashboardWindow)}
        window.show()
        window.hide()
        window.show()
        after_ids = {id(w) for w in self.app.topLevelWidgets() if isinstance(w, DashboardWindow)}
        self.assertIn(id(window), after_ids)
        self.assertTrue(after_ids.issubset(before_ids))


if __name__ == "__main__":
    unittest.main()
