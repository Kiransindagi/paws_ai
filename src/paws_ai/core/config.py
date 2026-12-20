import math
import os
from dataclasses import dataclass, field
from pathlib import Path

from paws_ai.core.paths import default_activity_database_path


def _default_activity_database_path() -> Path:
    return default_activity_database_path()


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
    ai_provider: str = "ollama"
    ai_fallback_provider: str = ""
    ai_fallback_model: str = ""
    local_only_mode: bool = True
    cloud_consent_granted: bool = False
    ollama_base_url: str = "http://127.0.0.1:11434"
    lmstudio_base_url: str = "http://127.0.0.1:1234/v1"
    llamacpp_base_url: str = "http://127.0.0.1:8080/v1"
    custom_ai_base_url: str = "http://127.0.0.1:8000/v1"
    ai_provider_from_env: bool = False
    ai_fallback_provider_from_env: bool = False
    ai_fallback_model_from_env: bool = False
    local_only_mode_from_env: bool = False
    cloud_consent_granted_from_env: bool = False
    ollama_base_url_from_env: bool = False
    lmstudio_base_url_from_env: bool = False
    llamacpp_base_url_from_env: bool = False
    custom_ai_base_url_from_env: bool = False
    semantic_memory_enabled: bool = False
    embedding_provider: str = ""
    embedding_model: str = ""
    memory_retention_days: float = 40.0
    semantic_memory_enabled_from_env: bool = False
    embedding_provider_from_env: bool = False
    embedding_model_from_env: bool = False
    memory_retention_days_from_env: bool = False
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
            ai_provider=os.getenv("PAWS_AI_PROVIDER", "ollama").strip() or "ollama",
            ai_fallback_provider=os.getenv("PAWS_AI_FALLBACK_PROVIDER", "").strip(),
            ai_fallback_model=os.getenv("PAWS_AI_FALLBACK_MODEL", "").strip(),
            local_only_mode=_parse_bool("PAWS_LOCAL_ONLY", True),
            cloud_consent_granted=_parse_bool("PAWS_CLOUD_CONSENT", False),
            ollama_base_url=(
                os.getenv("PAWS_OLLAMA_BASE_URL", "http://127.0.0.1:11434").strip()
                or "http://127.0.0.1:11434"
            ),
            lmstudio_base_url=(
                os.getenv("PAWS_LMSTUDIO_BASE_URL", "http://127.0.0.1:1234/v1").strip()
                or "http://127.0.0.1:1234/v1"
            ),
            llamacpp_base_url=(
                os.getenv("PAWS_LLAMACPP_BASE_URL", "http://127.0.0.1:8080/v1").strip()
                or "http://127.0.0.1:8080/v1"
            ),
            custom_ai_base_url=(
                os.getenv("PAWS_CUSTOM_AI_BASE_URL", "http://127.0.0.1:8000/v1").strip()
                or "http://127.0.0.1:8000/v1"
            ),
            ai_provider_from_env="PAWS_AI_PROVIDER" in os.environ,
            ai_fallback_provider_from_env="PAWS_AI_FALLBACK_PROVIDER" in os.environ,
            ai_fallback_model_from_env="PAWS_AI_FALLBACK_MODEL" in os.environ,
            local_only_mode_from_env="PAWS_LOCAL_ONLY" in os.environ,
            cloud_consent_granted_from_env="PAWS_CLOUD_CONSENT" in os.environ,
            ollama_base_url_from_env="PAWS_OLLAMA_BASE_URL" in os.environ,
            lmstudio_base_url_from_env="PAWS_LMSTUDIO_BASE_URL" in os.environ,
            llamacpp_base_url_from_env="PAWS_LLAMACPP_BASE_URL" in os.environ,
            custom_ai_base_url_from_env="PAWS_CUSTOM_AI_BASE_URL" in os.environ,
            semantic_memory_enabled=_parse_bool("PAWS_SEMANTIC_MEMORY_ENABLED", False),
            embedding_provider=os.getenv("PAWS_EMBEDDING_PROVIDER", "").strip(),
            embedding_model=os.getenv("PAWS_EMBEDDING_MODEL", "").strip(),
            memory_retention_days=float(os.getenv("PAWS_MEMORY_RETENTION_DAYS", "40")),
            semantic_memory_enabled_from_env="PAWS_SEMANTIC_MEMORY_ENABLED" in os.environ,
            embedding_provider_from_env="PAWS_EMBEDDING_PROVIDER" in os.environ,
            embedding_model_from_env="PAWS_EMBEDDING_MODEL" in os.environ,
            memory_retention_days_from_env="PAWS_MEMORY_RETENTION_DAYS" in os.environ,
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
        if settings.ai_provider_from_env and not settings.ai_provider.strip():
            raise ValueError("PAWS_AI_PROVIDER cannot be empty.")
        if (
            not math.isfinite(settings.memory_retention_days)
            or not 1.0 <= settings.memory_retention_days <= 365.0
        ):
            raise ValueError("PAWS_MEMORY_RETENTION_DAYS must be between 1 and 365.")
        return settings
