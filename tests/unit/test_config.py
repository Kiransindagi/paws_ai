import os
import unittest
from unittest.mock import patch

from paws_ai.core.config import Settings

_TEST_ENVIRONMENT = {"LOCALAPPDATA": r"C:\PAWS-AI-test"}


class SettingsMonitoringTests(unittest.TestCase):
    def test_monitoring_is_opt_in_by_default(self) -> None:
        with patch.dict(os.environ, _TEST_ENVIRONMENT, clear=True):
            settings = Settings.from_environment()

        self.assertFalse(settings.monitoring_enabled)
        self.assertEqual(settings.capture_interval_seconds, 5)
        self.assertEqual(settings.idle_threshold_seconds, 120)
        self.assertEqual(settings.detail_retention_hours, 24)
        self.assertEqual(settings.summary_retention_days, 40)

    def test_environment_can_enable_and_tune_monitoring(self) -> None:
        environment = {
            "PAWS_MONITORING_ENABLED": "yes",
            "PAWS_CAPTURE_INTERVAL_SECONDS": "7",
            "PAWS_IDLE_THRESHOLD_SECONDS": "90",
            "PAWS_DETAIL_RETENTION_HOURS": "12",
            "PAWS_SUMMARY_RETENTION_DAYS": "30",
            "PAWS_EXCLUDED_PROCESSES": "custom-vault.exe, secure-app.exe",
        }
        with patch.dict(
            os.environ,
            {**_TEST_ENVIRONMENT, **environment},
            clear=True,
        ):
            settings = Settings.from_environment()

        self.assertTrue(settings.monitoring_enabled)
        self.assertEqual(settings.capture_interval_seconds, 7)
        self.assertEqual(settings.idle_threshold_seconds, 90)
        self.assertEqual(settings.detail_retention_hours, 12)
        self.assertEqual(settings.summary_retention_days, 30)
        self.assertEqual(
            settings.excluded_processes,
            ("custom-vault.exe", "secure-app.exe"),
        )

    def test_invalid_monitoring_configuration_is_rejected(self) -> None:
        with (
            patch.dict(
                os.environ,
                {**_TEST_ENVIRONMENT, "PAWS_MONITORING_ENABLED": "sometimes"},
                clear=True,
            ),
            self.assertRaises(ValueError),
        ):
            Settings.from_environment()

        with (
            patch.dict(
                os.environ,
                {**_TEST_ENVIRONMENT, "PAWS_CAPTURE_INTERVAL_SECONDS": "nan"},
                clear=True,
            ),
            self.assertRaises(ValueError),
        ):
            Settings.from_environment()

        with (
            patch.dict(
                os.environ,
                {**_TEST_ENVIRONMENT, "PAWS_DETAIL_RETENTION_HOURS": "0"},
                clear=True,
            ),
            self.assertRaises(ValueError),
        ):
            Settings.from_environment()

        with (
            patch.dict(
                os.environ,
                {**_TEST_ENVIRONMENT, "PAWS_MOVEMENT_SPEED": "nan"},
                clear=True,
            ),
            self.assertRaises(ValueError),
        ):
            Settings.from_environment()


if __name__ == "__main__":
    unittest.main()
