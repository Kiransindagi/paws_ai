import math
from dataclasses import dataclass, replace

from paws_ai.intelligence.providers.manager import ProviderPolicy


@dataclass(frozen=True)
class LocalAISettings:
    local_ai_enabled: bool = False
    model_name: str = "qwen3:8b"
    inference_interval_seconds: int = 60
    confidence_threshold: float = 0.7
    ocr_classification_enabled: bool = True
    activity_insights_enabled: bool = True
    provider_id: str = "ollama"
    fallback_provider_id: str | None = None
    fallback_model_name: str = ""
    local_only_mode: bool = True
    cloud_consent_granted: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.local_ai_enabled, bool):
            raise ValueError("local_ai_enabled must be a bool.")
        if not isinstance(self.ocr_classification_enabled, bool):
            raise ValueError("ocr_classification_enabled must be a bool.")
        if not isinstance(self.activity_insights_enabled, bool):
            raise ValueError("activity_insights_enabled must be a bool.")
        if not isinstance(self.local_only_mode, bool):
            raise ValueError("local_only_mode must be a bool.")
        if not isinstance(self.cloud_consent_granted, bool):
            raise ValueError("cloud_consent_granted must be a bool.")
        if not self.model_name.strip():
            raise ValueError("model_name cannot be empty.")
        if not isinstance(self.provider_id, str) or not self.provider_id.strip():
            raise ValueError("provider_id cannot be empty.")
        if self.fallback_provider_id is not None and (
            not isinstance(self.fallback_provider_id, str)
            or not self.fallback_provider_id.strip()
        ):
            raise ValueError("fallback_provider_id must be None or a non-empty string.")
        if not isinstance(self.fallback_model_name, str):
            raise ValueError("fallback_model_name must be a string.")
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

    def to_provider_policy(self) -> ProviderPolicy:
        """Build the non-secret routing and privacy policy for ``AIProviderManager``."""
        return ProviderPolicy(
            local_only_mode=self.local_only_mode,
            cloud_consent_granted=self.cloud_consent_granted,
            primary_provider_id=self.provider_id.strip().lower(),
            primary_model=self.model_name.strip(),
            fallback_provider_id=(
                self.fallback_provider_id.strip().lower()
                if self.fallback_provider_id
                else None
            ),
            fallback_model=self.fallback_model_name.strip(),
            allow_local_to_cloud_fallback=False,
        )


def resolve_local_ai_settings(config, saved: LocalAISettings) -> LocalAISettings:
    """Resolve local AI preferences with explicit environment variable precedence.

    Mirrors ``resolve_retention_settings``: an explicitly set ``PAWS_*`` env var
    overrides the saved QSettings preference; otherwise the saved value is kept.
    """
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
    env_provider = getattr(config, "ai_provider", "").strip()
    provider_id = (
        env_provider.lower()
        if getattr(config, "ai_provider_from_env", False) and env_provider
        else saved.provider_id
    )
    if getattr(config, "ai_fallback_provider_from_env", False):
        raw_fallback = getattr(config, "ai_fallback_provider", "").strip().lower()
        fallback_provider_id: str | None = raw_fallback or None
    else:
        fallback_provider_id = saved.fallback_provider_id
    fallback_model_name = (
        getattr(config, "ai_fallback_model", "").strip()
        if getattr(config, "ai_fallback_model_from_env", False)
        else saved.fallback_model_name
    )
    local_only_mode = (
        config.local_only_mode
        if getattr(config, "local_only_mode_from_env", False)
        else saved.local_only_mode
    )
    cloud_consent_granted = (
        config.cloud_consent_granted
        if getattr(config, "cloud_consent_granted_from_env", False)
        else saved.cloud_consent_granted
    )
    return replace(
        saved,
        local_ai_enabled=local_ai_enabled,
        activity_insights_enabled=activity_insights_enabled,
        model_name=model_name,
        provider_id=provider_id,
        fallback_provider_id=fallback_provider_id,
        fallback_model_name=fallback_model_name,
        local_only_mode=local_only_mode,
        cloud_consent_granted=cloud_consent_granted,
    )
