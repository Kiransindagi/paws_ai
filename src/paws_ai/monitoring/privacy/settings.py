"""Persisted privacy, built-in browser detection, and exclusion settings."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from PySide6.QtCore import QSettings

if TYPE_CHECKING:
    from paws_ai.core.config import Settings


def _parse_csv(raw: object) -> tuple[str, ...]:
    if isinstance(raw, (list, tuple)):
        return tuple(str(item).strip() for item in raw if str(item).strip())
    if isinstance(raw, str):
        return tuple(part.strip() for part in raw.split(",") if part.strip())
    return ()


def _parse_bool(raw: object, default: bool) -> bool:
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        norm = raw.strip().casefold()
        if norm in {"1", "true", "yes", "on"}:
            return True
        if norm in {"0", "false", "no", "off"}:
            return False
    return default


@dataclass(frozen=True)
class PrivacySettings:
    """User-controlled built-in detection and local exclusion preferences."""

    browser_uia_enabled: bool = True
    browser_share_url_path: bool = False
    excluded_processes: tuple[str, ...] = ()
    excluded_domains: tuple[str, ...] = ()
    suppress_email_ocr: bool = True


class PrivacySettingsStore:
    _UIA_KEY = "privacy/browserUiaEnabled"
    _URL_PATH_KEY = "privacy/browserShareUrlPath"
    _EXCL_APPS_KEY = "privacy/excludedProcesses"
    _EXCL_DOMAINS_KEY = "privacy/excludedDomains"
    _SUPPRESS_EMAIL_KEY = "privacy/suppressEmailOcr"

    def __init__(self, settings: QSettings | None = None) -> None:
        self._settings = settings or QSettings("PAWS AI", "PAWS AI")

    def load(self) -> PrivacySettings:
        defaults = PrivacySettings()
        return PrivacySettings(
            browser_uia_enabled=_parse_bool(
                self._settings.value(self._UIA_KEY, defaults.browser_uia_enabled),
                defaults.browser_uia_enabled,
            ),
            browser_share_url_path=_parse_bool(
                self._settings.value(self._URL_PATH_KEY, defaults.browser_share_url_path),
                defaults.browser_share_url_path,
            ),
            excluded_processes=_parse_csv(self._settings.value(self._EXCL_APPS_KEY, "")),
            excluded_domains=_parse_csv(self._settings.value(self._EXCL_DOMAINS_KEY, "")),
            suppress_email_ocr=_parse_bool(
                self._settings.value(self._SUPPRESS_EMAIL_KEY, defaults.suppress_email_ocr),
                defaults.suppress_email_ocr,
            ),
        )

    def save(self, settings: PrivacySettings) -> None:
        self._settings.setValue(self._UIA_KEY, bool(settings.browser_uia_enabled))
        self._settings.setValue(self._URL_PATH_KEY, bool(settings.browser_share_url_path))
        self._settings.setValue(
            self._EXCL_APPS_KEY,
            ", ".join(p.strip() for p in settings.excluded_processes if p.strip()),
        )
        self._settings.setValue(
            self._EXCL_DOMAINS_KEY,
            ", ".join(d.strip() for d in settings.excluded_domains if d.strip()),
        )
        self._settings.setValue(self._SUPPRESS_EMAIL_KEY, bool(settings.suppress_email_ocr))
        self._settings.sync()


def resolve_privacy_settings(config: Settings, saved: PrivacySettings) -> PrivacySettings:
    """Resolve privacy settings with explicit environment variables taking precedence."""
    merged_procs = tuple(
        dict.fromkeys(
            p.strip() for p in (*config.excluded_processes, *saved.excluded_processes) if p.strip()
        )
    )
    merged_domains = tuple(
        dict.fromkeys(
            d.strip()
            for d in (*getattr(config, "excluded_domains", ()), *saved.excluded_domains)
            if d.strip()
        )
    )
    return replace(
        saved,
        excluded_processes=merged_procs,
        excluded_domains=merged_domains,
    )
