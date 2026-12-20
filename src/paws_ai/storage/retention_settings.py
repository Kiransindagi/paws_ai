"""Persisted, validated retention settings for detailed observations and daily summaries.

Values are stored in the same QSettings scope as the other PAWS AI preferences.
They take effect the next time the monitoring service starts, because
RetentionManager reads its windows once at construction.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from paws_ai.core.config import Settings

from PySide6.QtCore import QSettings

DETAIL_MIN_HOURS = 1.0
DETAIL_MAX_HOURS = 168.0
SUMMARY_MIN_DAYS = 1.0
SUMMARY_MAX_DAYS = 365.0


@dataclass(frozen=True)
class RetentionSettings:
    detail_retention_hours: float = 24.0
    summary_retention_days: float = 40.0

    def __post_init__(self) -> None:
        if not math.isfinite(self.detail_retention_hours) or not (
            DETAIL_MIN_HOURS <= self.detail_retention_hours <= DETAIL_MAX_HOURS
        ):
            raise ValueError(
                f"Detail retention must be between {DETAIL_MIN_HOURS:g} and "
                f"{DETAIL_MAX_HOURS:g} hours."
            )
        if not math.isfinite(self.summary_retention_days) or not (
            SUMMARY_MIN_DAYS <= self.summary_retention_days <= SUMMARY_MAX_DAYS
        ):
            raise ValueError(
                f"Summary retention must be between {SUMMARY_MIN_DAYS:g} and "
                f"{SUMMARY_MAX_DAYS:g} days."
            )


class RetentionSettingsStore:
    _DETAIL_KEY = "retention/detailHours"
    _SUMMARY_KEY = "retention/summaryDays"

    def __init__(self, settings: QSettings | None = None) -> None:
        self._settings = settings or QSettings("PAWS AI", "PAWS AI")

    def load(self) -> RetentionSettings:
        defaults = RetentionSettings()
        try:
            raw_detail = self._settings.value(
                self._DETAIL_KEY,
                defaults.detail_retention_hours,
            )
            raw_summary = self._settings.value(
                self._SUMMARY_KEY,
                defaults.summary_retention_days,
            )
            detail = float(str(raw_detail))
            summary = float(str(raw_summary))
            return RetentionSettings(detail, summary)
        except (TypeError, ValueError):
            # A stored value that fails validation falls back to the defaults.
            return defaults

    def save(self, settings: RetentionSettings) -> None:
        self._settings.setValue(self._DETAIL_KEY, settings.detail_retention_hours)
        self._settings.setValue(self._SUMMARY_KEY, settings.summary_retention_days)
        self._settings.sync()


def resolve_retention_settings(config: Settings, saved: RetentionSettings) -> Settings:
    """Return the config with retention values chosen by precedence.

    An explicitly set environment variable wins. Otherwise the saved value is
    used. Returns a copy of ``config`` with the resolved retention windows.
    """
    detail = (
        config.detail_retention_hours
        if config.detail_retention_from_env
        else saved.detail_retention_hours
    )
    summary = (
        config.summary_retention_days
        if config.summary_retention_from_env
        else saved.summary_retention_days
    )
    return replace(config, detail_retention_hours=detail, summary_retention_days=summary)
