from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from paws_ai.intelligence.providers.manager import ProviderPolicy

if TYPE_CHECKING:
    from paws_ai.core.config import Settings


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
    ollama_base_url: str = "http://127.0.0.1:11434"
    lmstudio_base_url: str = "http://127.0.0.1:1234/v1"
    llamacpp_base_url: str = "http://127.0.0.1:8080/v1"
    custom_base_url: str = "http://127.0.0.1:8000/v1"
    custom_local_execution: bool = True
    allow_local_to_cloud_fallback: bool = False
    semantic_memory_enabled: bool = False
    embedding_provider_id: str = ""
    embedding_model_name: str = ""
    memory_retention_days: float = 40.0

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
        if not isinstance(self.custom_local_execution, bool):
            raise ValueError("custom_local_execution must be a bool.")
        if not isinstance(self.allow_local_to_cloud_fallback, bool):
            raise ValueError("allow_local_to_cloud_fallback must be a bool.")
        if not isinstance(self.semantic_memory_enabled, bool):
            raise ValueError("semantic_memory_enabled must be a bool.")
        if not isinstance(self.embedding_provider_id, str):
            raise ValueError("embedding_provider_id must be a string.")
        if not isinstance(self.embedding_model_name, str):
            raise ValueError("embedding_model_name must be a string.")
        if (
            isinstance(self.memory_retention_days, bool)
            or not math.isfinite(float(self.memory_retention_days))
            or not 1.0 <= float(self.memory_retention_days) <= 365.0
        ):
            raise ValueError("memory_retention_days must be between 1 and 365.")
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
        for field_name in (
            "ollama_base_url",
            "lmstudio_base_url",
            "llamacpp_base_url",
            "custom_base_url",
        ):
            url = getattr(self, field_name)
            if not isinstance(url, str) or not url.strip():
                raise ValueError(f"{field_name} cannot be empty.")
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
            allow_local_to_cloud_fallback=self.allow_local_to_cloud_fallback,
        )


def resolve_local_ai_settings(config: Settings, saved: LocalAISettings) -> LocalAISettings:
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
    ollama_base_url = (
        getattr(config, "ollama_base_url", saved.ollama_base_url).strip()
        if getattr(config, "ollama_base_url_from_env", False)
        else saved.ollama_base_url
    )
    lmstudio_base_url = (
        getattr(config, "lmstudio_base_url", saved.lmstudio_base_url).strip()
        if getattr(config, "lmstudio_base_url_from_env", False)
        else saved.lmstudio_base_url
    )
    llamacpp_base_url = (
        getattr(config, "llamacpp_base_url", saved.llamacpp_base_url).strip()
        if getattr(config, "llamacpp_base_url_from_env", False)
        else saved.llamacpp_base_url
    )
    custom_base_url = (
        getattr(config, "custom_ai_base_url", saved.custom_base_url).strip()
        if getattr(config, "custom_ai_base_url_from_env", False)
        else saved.custom_base_url
    )
    semantic_memory_enabled = (
        config.semantic_memory_enabled
        if getattr(config, "semantic_memory_enabled_from_env", False)
        else saved.semantic_memory_enabled
    )
    embedding_provider_id = (
        getattr(config, "embedding_provider", "").strip().lower()
        if getattr(config, "embedding_provider_from_env", False)
        else saved.embedding_provider_id
    )
    embedding_model_name = (
        getattr(config, "embedding_model", "").strip()
        if getattr(config, "embedding_model_from_env", False)
        else saved.embedding_model_name
    )
    memory_retention_days = (
        float(config.memory_retention_days)
        if getattr(config, "memory_retention_days_from_env", False)
        else saved.memory_retention_days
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
        ollama_base_url=ollama_base_url or saved.ollama_base_url,
        lmstudio_base_url=lmstudio_base_url or saved.lmstudio_base_url,
        llamacpp_base_url=llamacpp_base_url or saved.llamacpp_base_url,
        custom_base_url=custom_base_url or saved.custom_base_url,
        semantic_memory_enabled=semantic_memory_enabled,
        embedding_provider_id=embedding_provider_id,
        embedding_model_name=embedding_model_name,
        memory_retention_days=memory_retention_days,
    )
