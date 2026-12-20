import math
import os
from dataclasses import dataclass, field
from pathlib import Path


def _default_activity_database_path() -> Path:
    configured_directory = os.getenv("PAWS_DATA_DIR")
    if configured_directory:
        return Path(configured_directory).expanduser() / "activity.sqlite3"
    local_app_data = os.getenv("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "PAWS AI" / "activity.sqlite3"
    return Path.home() / "AppData" / "Local" / "PAWS AI" / "activity.sqlite3"


def _parse_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    normalized = value.strip().casefold()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be a boolean value.")


def _parse_list(name: str) -> tuple[str, ...]:
    return tuple(
        entry.strip()
        for entry in os.getenv(name, "").split(",")
        if entry.strip()
    )


@dataclass(frozen=True)
class Settings:
    toggle_hotkey: str = "<ctrl>+<alt>+p"
    quit_hotkey: str = "<ctrl>+<alt>+q"
    movement_speed: float = 85.0
    movement_interval_ms: int = 16
    monitoring_enabled: bool = False
    capture_interval_seconds: float = 5.0
    max_capture_interval_seconds: float = 60.0
    idle_threshold_seconds: float = 120.0
    idle_interval_seconds: float = 60.0
    detail_retention_hours: float = 24.0
    summary_retention_days: float = 40.0
    detail_retention_from_env: bool = False
    summary_retention_from_env: bool = False
    local_ai_enabled: bool = False
    activity_insights_enabled: bool = False
    local_ai_model: str = ""
    local_ai_enabled_from_env: bool = False
    activity_insights_enabled_from_env: bool = False
    local_ai_model_from_env: bool = False
    activity_database_path: Path = field(
        default_factory=_default_activity_database_path
    )
    excluded_processes: tuple[str, ...] = ()
    sensitive_title_terms: tuple[str, ...] = ()

    @classmethod
    def from_environment(cls) -> "Settings":
        settings = cls(
            toggle_hotkey=os.getenv("PAWS_HOTKEY_TOGGLE", cls.toggle_hotkey),
            quit_hotkey=os.getenv("PAWS_HOTKEY_QUIT", cls.quit_hotkey),
            movement_speed=float(os.getenv("PAWS_MOVEMENT_SPEED", cls.movement_speed)),
            movement_interval_ms=int(
                os.getenv("PAWS_MOVEMENT_INTERVAL_MS", cls.movement_interval_ms)
            ),
            monitoring_enabled=_parse_bool("PAWS_MONITORING_ENABLED", False),
            capture_interval_seconds=float(
                os.getenv("PAWS_CAPTURE_INTERVAL_SECONDS", "5")
            ),
            max_capture_interval_seconds=float(
                os.getenv("PAWS_MAX_CAPTURE_INTERVAL_SECONDS", "60")
            ),
            idle_threshold_seconds=float(
                os.getenv("PAWS_IDLE_THRESHOLD_SECONDS", "120")
            ),
            idle_interval_seconds=float(
                os.getenv("PAWS_IDLE_INTERVAL_SECONDS", "60")
            ),
            detail_retention_hours=float(
                os.getenv("PAWS_DETAIL_RETENTION_HOURS", "24")
            ),
            summary_retention_days=float(
                os.getenv("PAWS_SUMMARY_RETENTION_DAYS", "40")
            ),
            detail_retention_from_env="PAWS_DETAIL_RETENTION_HOURS" in os.environ,
            summary_retention_from_env="PAWS_SUMMARY_RETENTION_DAYS" in os.environ,
            local_ai_enabled=_parse_bool("PAWS_LOCAL_AI_ENABLED", False),
            activity_insights_enabled=_parse_bool("PAWS_ACTIVITY_INSIGHTS_ENABLED", False),
            local_ai_model=os.getenv("PAWS_LOCAL_AI_MODEL", "").strip(),
            local_ai_enabled_from_env="PAWS_LOCAL_AI_ENABLED" in os.environ,
            activity_insights_enabled_from_env="PAWS_ACTIVITY_INSIGHTS_ENABLED" in os.environ,
            local_ai_model_from_env="PAWS_LOCAL_AI_MODEL" in os.environ,
            activity_database_path=Path(
                os.getenv(
                    "PAWS_ACTIVITY_DATABASE",
                    str(_default_activity_database_path()),
                )
            ).expanduser(),
            excluded_processes=_parse_list("PAWS_EXCLUDED_PROCESSES"),
            sensitive_title_terms=_parse_list("PAWS_SENSITIVE_TITLE_TERMS"),
        )
        if not settings.toggle_hotkey or not settings.quit_hotkey:
            raise ValueError("Global hotkeys cannot be empty.")
        if settings.toggle_hotkey == settings.quit_hotkey:
            raise ValueError("Toggle and quit hotkeys must be different.")
        if not math.isfinite(settings.movement_speed) or settings.movement_speed <= 0:
            raise ValueError("PAWS_MOVEMENT_SPEED must be greater than zero.")
        if settings.movement_interval_ms <= 0:
            raise ValueError("PAWS_MOVEMENT_INTERVAL_MS must be greater than zero.")
        if (
            not math.isfinite(settings.capture_interval_seconds)
            or settings.capture_interval_seconds <= 0
        ):
            raise ValueError("PAWS_CAPTURE_INTERVAL_SECONDS must be greater than zero.")
        if (
            not math.isfinite(settings.max_capture_interval_seconds)
            or settings.max_capture_interval_seconds < settings.capture_interval_seconds
        ):
            raise ValueError(
                "PAWS_MAX_CAPTURE_INTERVAL_SECONDS must be at least the base interval."
            )
        if (
            not math.isfinite(settings.idle_threshold_seconds)
            or settings.idle_threshold_seconds <= 0
        ):
            raise ValueError("PAWS_IDLE_THRESHOLD_SECONDS must be greater than zero.")
        if (
            not math.isfinite(settings.idle_interval_seconds)
            or settings.idle_interval_seconds < settings.capture_interval_seconds
        ):
            raise ValueError(
                "PAWS_IDLE_INTERVAL_SECONDS must be at least the base interval."
            )
        if (
            not math.isfinite(settings.detail_retention_hours)
            or settings.detail_retention_hours <= 0
        ):
            raise ValueError("PAWS_DETAIL_RETENTION_HOURS must be greater than zero.")
        if (
            not math.isfinite(settings.summary_retention_days)
            or settings.summary_retention_days <= 0
        ):
            raise ValueError("PAWS_SUMMARY_RETENTION_DAYS must be greater than zero.")
        return settings
