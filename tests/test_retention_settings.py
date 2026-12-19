import tempfile
import unittest
from dataclasses import dataclass, replace
from pathlib import Path

from PySide6.QtCore import QSettings

from paws_ai.retention_settings import (
    DETAIL_MAX_HOURS,
    SUMMARY_MAX_DAYS,
    RetentionSettings,
    RetentionSettingsStore,
    resolve_retention_settings,
)


class RetentionValidationTests(unittest.TestCase):
    def test_defaults_match_the_documented_retention_windows(self) -> None:
        defaults = RetentionSettings()
        self.assertEqual(defaults.detail_retention_hours, 24.0)
        self.assertEqual(defaults.summary_retention_days, 40.0)

    def test_limits_are_enforced_at_both_ends(self) -> None:
        with self.assertRaises(ValueError):
            RetentionSettings(detail_retention_hours=0.5)
        with self.assertRaises(ValueError):
            RetentionSettings(detail_retention_hours=DETAIL_MAX_HOURS + 1)
        with self.assertRaises(ValueError):
            RetentionSettings(summary_retention_days=0.0)
        with self.assertRaises(ValueError):
            RetentionSettings(summary_retention_days=SUMMARY_MAX_DAYS + 1)

    def test_non_finite_values_are_rejected(self) -> None:
        with self.assertRaises(ValueError):
            RetentionSettings(detail_retention_hours=float("nan"))
        with self.assertRaises(ValueError):
            RetentionSettings(summary_retention_days=float("inf"))


@dataclass(frozen=True)
class _ConfigStub:
    detail_retention_hours: float = 24.0
    detail_retention_from_env: bool = False
    summary_retention_days: float = 40.0
    summary_retention_from_env: bool = False


class RetentionPrecedenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._saved = RetentionSettings(
            detail_retention_hours=48.0,
            summary_retention_days=90.0,
        )

    def test_env_var_wins_over_saved_value(self) -> None:
        config = _ConfigStub(
            detail_retention_hours=12.0,
            detail_retention_from_env=True,
            summary_retention_days=30.0,
            summary_retention_from_env=True,
        )
        resolved = resolve_retention_settings(config, self._saved)
        self.assertEqual(resolved.detail_retention_hours, 12.0)
        self.assertEqual(resolved.summary_retention_days, 30.0)

    def test_saved_value_used_when_env_var_not_set(self) -> None:
        config = _ConfigStub()
        resolved = resolve_retention_settings(config, self._saved)
        self.assertEqual(resolved.detail_retention_hours, 48.0)
        self.assertEqual(resolved.summary_retention_days, 90.0)

    def test_env_detail_wins_saved_summary_stays(self) -> None:
        config = _ConfigStub(
            detail_retention_hours=72.0,
            detail_retention_from_env=True,
        )
        resolved = resolve_retention_settings(config, self._saved)
        self.assertEqual(resolved.detail_retention_hours, 72.0)
        self.assertEqual(resolved.summary_retention_days, 90.0)

    def test_env_summary_wins_saved_detail_stays(self) -> None:
        config = _ConfigStub(
            summary_retention_days=7.0,
            summary_retention_from_env=True,
        )
        resolved = resolve_retention_settings(config, self._saved)
        self.assertEqual(resolved.detail_retention_hours, 48.0)
        self.assertEqual(resolved.summary_retention_days, 7.0)

    def test_resolve_returns_copy_not_original_config(self) -> None:
        config = _ConfigStub()
        resolved = resolve_retention_settings(config, self._saved)
        self.assertIsNot(resolved, config)
        # The original config must be unchanged.
        self.assertEqual(config.detail_retention_hours, 24.0)
        self.assertEqual(config.summary_retention_days, 40.0)


class RetentionPersistenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.ini = QSettings(str(Path(self._tmp.name) / "retention.ini"),
                             QSettings.Format.IniFormat)
        self.store = RetentionSettingsStore(self.ini)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_saved_values_round_trip_across_store_instances(self) -> None:
        self.store.save(RetentionSettings(detail_retention_hours=48.0, summary_retention_days=90.0))
        reloaded = RetentionSettingsStore(self.ini).load()
        self.assertEqual(reloaded.detail_retention_hours, 48.0)
        self.assertEqual(reloaded.summary_retention_days, 90.0)

    def test_missing_values_load_the_defaults(self) -> None:
        self.assertEqual(self.store.load(), RetentionSettings())

    def test_invalid_stored_value_falls_back_to_defaults(self) -> None:
        self.ini.setValue("retention/detailHours", 0.1)
        self.ini.setValue("retention/summaryDays", 40.0)
        self.ini.sync()
        self.assertEqual(self.store.load(), RetentionSettings())

    def test_non_numeric_stored_value_falls_back_to_defaults(self) -> None:
        self.ini.setValue("retention/detailHours", "soon")
        self.ini.setValue("retention/summaryDays", 40.0)
        self.ini.sync()
        self.assertEqual(self.store.load(), RetentionSettings())


if __name__ == "__main__":
    unittest.main()
