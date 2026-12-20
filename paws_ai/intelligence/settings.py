import math
from dataclasses import dataclass


@dataclass(frozen=True)
class LocalAISettings:
    local_ai_enabled: bool = False
    model_name: str = "qwen3:8b"
    inference_interval_seconds: int = 60
    confidence_threshold: float = 0.7
    ocr_classification_enabled: bool = True
    activity_insights_enabled: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.local_ai_enabled, bool):
            raise ValueError("local_ai_enabled must be a bool.")
        if not isinstance(self.ocr_classification_enabled, bool):
            raise ValueError("ocr_classification_enabled must be a bool.")
        if not isinstance(self.activity_insights_enabled, bool):
            raise ValueError("activity_insights_enabled must be a bool.")
        if not self.model_name.strip():
            raise ValueError("model_name cannot be empty.")
        if type(self.inference_interval_seconds) is not int or not (
            15 <= self.inference_interval_seconds <= 600
        ):
            raise ValueError(
                "inference_interval_seconds must be an integer from 15 to 600."
            )
        if (
            not math.isfinite(self.confidence_threshold)
            or not 0.5 <= self.confidence_threshold <= 0.95
        ):
            raise ValueError("confidence_threshold must be between 0.5 and 0.95.")


def resolve_local_ai_settings(config, saved: LocalAISettings) -> LocalAISettings:
    """Resolve local AI preferences with explicit environment variable precedence.

    Mirrors ``resolve_retention_settings``: an explicitly set ``PAWS_*`` env var
    overrides the saved QSettings preference; otherwise the saved value is kept.
    """
    from dataclasses import replace

    local_ai_enabled = (
        config.local_ai_enabled
        if getattr(config, "local_ai_enabled_from_env", False)
        else saved.local_ai_enabled
    )
    activity_insights_enabled = (
        config.activity_insights_enabled
        if getattr(config, "activity_insights_enabled_from_env", False)
        else saved.activity_insights_enabled
    )
    env_model = getattr(config, "local_ai_model", "").strip()
    model_name = (
        env_model
        if getattr(config, "local_ai_model_from_env", False) and env_model
        else saved.model_name
    )
    return replace(
        saved,
        local_ai_enabled=local_ai_enabled,
        activity_insights_enabled=activity_insights_enabled,
        model_name=model_name,
    )
