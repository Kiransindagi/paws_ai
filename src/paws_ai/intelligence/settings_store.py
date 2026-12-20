import logging

from PySide6.QtCore import QSettings

from paws_ai.intelligence.providers.ollama import normalize_http_base_url
from paws_ai.intelligence.settings import LocalAISettings

logger = logging.getLogger(__name__)


class LocalAISettingsStore:
    """Persist local intelligence preferences with the application's Qt settings."""

    _KEYS = {
        "local_ai_enabled": "intelligence/localAIEnabled",
        "model_name": "intelligence/modelName",
        "inference_interval_seconds": "intelligence/inferenceIntervalSeconds",
        "confidence_threshold": "intelligence/confidenceThreshold",
        "ocr_classification_enabled": "intelligence/ocrClassificationEnabled",
        "activity_insights_enabled": "intelligence/activityInsightsEnabled",
        "provider_id": "intelligence/providerId",
        "fallback_provider_id": "intelligence/fallbackProviderId",
        "fallback_model_name": "intelligence/fallbackModelName",
        "local_only_mode": "intelligence/localOnlyMode",
        "cloud_consent_granted": "intelligence/cloudConsentGranted",
        "ollama_base_url": "intelligence/ollamaBaseUrl",
        "lmstudio_base_url": "intelligence/lmstudioBaseUrl",
        "llamacpp_base_url": "intelligence/llamacppBaseUrl",
        "custom_base_url": "intelligence/customBaseUrl",
        "custom_local_execution": "intelligence/customLocalExecution",
        "allow_local_to_cloud_fallback": "intelligence/allowLocalToCloudFallback",
        "semantic_memory_enabled": "intelligence/semanticMemoryEnabled",
        "embedding_provider_id": "intelligence/embeddingProviderId",
        "embedding_model_name": "intelligence/embeddingModelName",
        "memory_retention_days": "intelligence/memoryRetentionDays",
    }

    def __init__(self, settings: QSettings | None = None) -> None:
        self._settings = settings or QSettings("PAWS AI", "PAWS AI")

    def load(self) -> LocalAISettings:
        defaults = LocalAISettings()
        model_name = self._settings.value(
            self._KEYS["model_name"],
            defaults.model_name,
        )
        if not isinstance(model_name, str) or not model_name.strip():
            logger.warning("Ignoring invalid stored local model name.")
            model_name = defaults.model_name
        threshold = self._settings.value(
            self._KEYS["confidence_threshold"],
            defaults.confidence_threshold,
        )
        if isinstance(threshold, bool) or not isinstance(threshold, (int, float, str)):
            logger.warning("Ignoring invalid stored confidence threshold.")
            confidence_threshold = defaults.confidence_threshold
        else:
            try:
                confidence_threshold = float(threshold)
            except (TypeError, ValueError):
                logger.warning("Ignoring invalid stored confidence threshold.")
                confidence_threshold = defaults.confidence_threshold
        if not 0.5 <= confidence_threshold <= 0.95:
            logger.warning("Ignoring out-of-range stored confidence threshold.")
            confidence_threshold = defaults.confidence_threshold

        provider_id = self._settings.value(
            self._KEYS["provider_id"],
            defaults.provider_id,
        )
        if not isinstance(provider_id, str) or not provider_id.strip():
            logger.warning("Ignoring invalid stored AI provider id.")
            provider_id = defaults.provider_id

        raw_fallback_provider = self._settings.value(
            self._KEYS["fallback_provider_id"],
            "",
        )
        if isinstance(raw_fallback_provider, str) and raw_fallback_provider.strip():
            fallback_provider_id: str | None = raw_fallback_provider.strip().lower()
        else:
            fallback_provider_id = None

        raw_fallback_model = self._settings.value(
            self._KEYS["fallback_model_name"],
            defaults.fallback_model_name,
        )
        fallback_model_name = (
            raw_fallback_model.strip() if isinstance(raw_fallback_model, str) else ""
        )

        return LocalAISettings(
            local_ai_enabled=self._read_bool(
                "local_ai_enabled",
                defaults.local_ai_enabled,
            ),
            model_name=model_name.strip(),
            inference_interval_seconds=self._read_int(
                "inference_interval_seconds",
                defaults.inference_interval_seconds,
                15,
                600,
            ),
            confidence_threshold=confidence_threshold,
            ocr_classification_enabled=self._read_bool(
                "ocr_classification_enabled",
                defaults.ocr_classification_enabled,
            ),
            activity_insights_enabled=self._read_bool(
                "activity_insights_enabled",
                defaults.activity_insights_enabled,
            ),
            provider_id=provider_id.strip().lower(),
            fallback_provider_id=fallback_provider_id,
            fallback_model_name=fallback_model_name,
            local_only_mode=self._read_bool(
                "local_only_mode",
                defaults.local_only_mode,
            ),
            cloud_consent_granted=self._read_bool(
                "cloud_consent_granted",
                defaults.cloud_consent_granted,
            ),
            ollama_base_url=normalize_http_base_url(
                self._read_non_empty_str(
                    "ollama_base_url",
                    defaults.ollama_base_url,
                )
            ),
            lmstudio_base_url=normalize_http_base_url(
                self._read_non_empty_str(
                    "lmstudio_base_url",
                    defaults.lmstudio_base_url,
                )
            ),
            llamacpp_base_url=normalize_http_base_url(
                self._read_non_empty_str(
                    "llamacpp_base_url",
                    defaults.llamacpp_base_url,
                )
            ),
            custom_base_url=normalize_http_base_url(
                self._read_non_empty_str(
                    "custom_base_url",
                    defaults.custom_base_url,
                )
            ),
            custom_local_execution=self._read_bool(
                "custom_local_execution",
                defaults.custom_local_execution,
            ),
            allow_local_to_cloud_fallback=self._read_bool(
                "allow_local_to_cloud_fallback",
                defaults.allow_local_to_cloud_fallback,
            ),
            semantic_memory_enabled=self._read_bool(
                "semantic_memory_enabled",
                defaults.semantic_memory_enabled,
            ),
            embedding_provider_id=self._read_str("embedding_provider_id", "").lower(),
            embedding_model_name=self._read_str("embedding_model_name", ""),
            memory_retention_days=self._read_float(
                "memory_retention_days",
                defaults.memory_retention_days,
                1.0,
                365.0,
            ),
        )

    def save(self, preferences: LocalAISettings) -> None:
        values = {
            "local_ai_enabled": preferences.local_ai_enabled,
            "model_name": preferences.model_name,
            "inference_interval_seconds": preferences.inference_interval_seconds,
            "confidence_threshold": preferences.confidence_threshold,
            "ocr_classification_enabled": preferences.ocr_classification_enabled,
            "activity_insights_enabled": preferences.activity_insights_enabled,
            "provider_id": preferences.provider_id.strip().lower(),
            "fallback_provider_id": (
                preferences.fallback_provider_id.strip().lower()
                if preferences.fallback_provider_id
                else ""
            ),
            "fallback_model_name": preferences.fallback_model_name.strip(),
            "local_only_mode": preferences.local_only_mode,
            "cloud_consent_granted": preferences.cloud_consent_granted,
            "ollama_base_url": preferences.ollama_base_url.strip(),
            "lmstudio_base_url": preferences.lmstudio_base_url.strip(),
            "llamacpp_base_url": preferences.llamacpp_base_url.strip(),
            "custom_base_url": preferences.custom_base_url.strip(),
            "custom_local_execution": preferences.custom_local_execution,
            "allow_local_to_cloud_fallback": preferences.allow_local_to_cloud_fallback,
            "semantic_memory_enabled": preferences.semantic_memory_enabled,
            "embedding_provider_id": preferences.embedding_provider_id.strip().lower(),
            "embedding_model_name": preferences.embedding_model_name.strip(),
            "memory_retention_days": float(preferences.memory_retention_days),
        }
        for name, value in values.items():
            self._settings.setValue(self._KEYS[name], value)
        self._settings.sync()
        if self._settings.status() != QSettings.Status.NoError:
            raise OSError(
                f"Could not persist local intelligence settings: "
                f"{self._settings.status()}"
            )

    def _read_non_empty_str(self, name: str, default: str) -> str:
        value = self._settings.value(self._KEYS[name], default)
        if not isinstance(value, str) or not value.strip():
            return default
        return value.strip()

    def _read_str(self, name: str, default: str) -> str:
        value = self._settings.value(self._KEYS[name], default)
        if not isinstance(value, str):
            return default
        return value.strip()

    def _read_float(
        self,
        name: str,
        default: float,
        minimum: float,
        maximum: float,
    ) -> float:
        value = self._settings.value(self._KEYS[name], default)
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            logger.warning("Ignoring invalid stored setting %s.", name)
            return default
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            logger.warning("Ignoring invalid stored setting %s.", name)
            return default
        if not minimum <= parsed <= maximum:
            logger.warning("Ignoring out-of-range stored setting %s.", name)
            return default
        return parsed

    def _read_bool(self, name: str, default: bool) -> bool:
        value = self._settings.value(self._KEYS[name], default)
        if isinstance(value, bool):
            return value
        if isinstance(value, int) and value in (0, 1):
            return bool(value)
        if isinstance(value, str):
            normalized = value.strip().casefold()
            if normalized in {"true", "1", "yes", "on"}:
                return True
            if normalized in {"false", "0", "no", "off"}:
                return False
        logger.warning("Ignoring invalid stored setting %s.", name)
        return default

    def _read_int(
        self,
        name: str,
        default: int,
        minimum: int,
        maximum: int,
    ) -> int:
        value = self._settings.value(self._KEYS[name], default)
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            logger.warning("Ignoring invalid stored setting %s.", name)
            return default
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            logger.warning("Ignoring invalid stored setting %s.", name)
            return default
        if not minimum <= parsed <= maximum:
            logger.warning("Ignoring out-of-range stored setting %s.", name)
            return default
        return parsed
