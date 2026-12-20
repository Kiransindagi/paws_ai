from __future__ import annotations

import hashlib
import logging
import queue
import sqlite3
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from paws_ai.core.taxonomy import parse_model_category
from paws_ai.intelligence.classification.analyzer import ProductivityAnalyzer
from paws_ai.intelligence.classification.classifier import (
    MAX_OCR_CHARS,
    ActivityClassifier,
    InvalidClassification,
)
from paws_ai.intelligence.models import (
    ActivityCategory,
    ActivityClassification,
    ClassificationSource,
    ClassifiedObservation,
    InferenceStatus,
)
from paws_ai.intelligence.providers.base import (
    AIProviderError,
    AIRequest,
    AuthenticationError,
    InsufficientResourceError,
    ModelInfo,
    ModelNotFoundError,
    PrivacyPolicyError,
    RequestCancelledError,
    is_ai_provider,
)
from paws_ai.intelligence.providers.manager import AIProviderManager
from paws_ai.intelligence.providers.ollama import (
    InferenceCancelled,
    LocalAIError,
    LocalAIProvider,
    LocalModel,
    RuntimeStatus,
)
from paws_ai.intelligence.providers.registry import register_builtin_providers
from paws_ai.intelligence.providers.reliability import (
    BANNER_AI_RESTORED,
    BANNER_AI_UNAVAILABLE,
)
from paws_ai.intelligence.providers.resources import (
    DEFAULT_SAFETY_RESERVE_BYTES,
    HardwareSnapshot,
    ModelSuitability,
    assess_local_model_suitability,
    available_system_memory_bytes,
    detect_hardware,
)
from paws_ai.intelligence.settings import LocalAISettings
from paws_ai.monitoring.models import ActivityObservation
from paws_ai.storage.database import ActivityStore

logger = logging.getLogger(__name__)

_MAX_QUEUE_SIZE = 32
_CLASSIFICATION_CACHE_SECONDS = 600.0
_MAX_CACHE_ENTRIES = 1_000
_MODEL_MEMORY_RESERVE_BYTES = DEFAULT_SAFETY_RESERVE_BYTES
_RECOVERY_CHECK_INTERVAL_SECONDS = 30.0
_ALLOWED_MODEL_KEYS = frozenset(
    {
        "activity",
        "confidence",
        "evidence_fields",
        "secondary_category",
        "learning_mode",
        "topic",
        "reason",
    }
)
_CATEGORY_ALIASES = {
    "development": "coding",
    "programming": "coding",
    "software_development": "coding",
    "study": "learning",
    "education": "learning",
    "tutorial": "learning",
    "email": "communication",
    "messaging": "communication",
    "chat": "communication",
    "video": "entertainment",
    "music": "entertainment",
    "media": "entertainment",
    "web_browsing": "browsing",
    "web": "browsing",
    "social": "social_media",
    "meeting": "meetings",
    "job": "job_search",
    "career": "job_search",
    "admin": "administration",
    "productivity": "administration",
    "docs": "reading",
    "documentation": "reading",
    "analysis": "data_analysis",
    "analytics": "data_analysis",
    "debugging_testing": "debugging",
    "testing": "debugging",
}


def _normalize_provider_payload(
    payload: object,
    observation: ActivityObservation,
    *,
    use_ocr: bool,
) -> Mapping[str, object]:
    """Normalize minor schema quirks emitted by small local/free LLMs."""
    if not isinstance(payload, Mapping):
        return {}
    normalized: dict[str, object] = {}

    raw_activity = payload.get("activity")
    if raw_activity is None and "category" in payload:
        raw_activity = payload.get("category")
    if isinstance(raw_activity, str):
        cleaned = raw_activity.strip().casefold().replace("-", "_").replace(" ", "_")
        try:
            normalized["activity"] = parse_model_category(cleaned).value
        except ValueError:
            normalized["activity"] = _CATEGORY_ALIASES.get(cleaned, raw_activity.strip())
    elif raw_activity is not None:
        normalized["activity"] = raw_activity

    raw_confidence = payload.get("confidence")
    if isinstance(raw_confidence, (int, float)) and not isinstance(raw_confidence, bool):
        conf_val = float(raw_confidence)
        if 1.0 < conf_val <= 100.0:
            conf_val = conf_val / 100.0
        normalized["confidence"] = conf_val
    elif isinstance(raw_confidence, str):
        cleaned_conf = raw_confidence.strip().rstrip("%")
        try:
            conf_val = float(cleaned_conf)
            if 1.0 < conf_val <= 100.0 or raw_confidence.strip().endswith("%"):
                conf_val = conf_val / 100.0
            normalized["confidence"] = conf_val
        except ValueError:
            normalized["confidence"] = raw_confidence
    elif raw_confidence is not None:
        normalized["confidence"] = raw_confidence

    available = {
        "application": bool(observation.application[:200].strip()),
        "domain": bool(observation.domain[:200].strip()),
        "window_title": bool(observation.window_title[:500].strip()),
        "ocr_text": bool(
            use_ocr
            and not observation.ocr_suppressed_sensitive
            and observation.ocr_text
            and observation.ocr_text[:MAX_OCR_CHARS].strip()
        ),
    }
    raw_evidence = payload.get("evidence_fields")
    if raw_evidence is None and "evidence" in payload:
        raw_evidence = payload.get("evidence")
    if isinstance(raw_evidence, str):
        raw_evidence = [raw_evidence]
    if isinstance(raw_evidence, list):
        mapped: list[str] = []
        for item in raw_evidence:
            if not isinstance(item, str):
                continue
            token = item.strip().casefold().replace(" ", "_")
            if token in available and available[token] and token not in mapped:
                mapped.append(token)
        if not mapped and normalized.get("activity") not in {None, "", "unknown"}:
            if available["window_title"]:
                mapped.append("window_title")
            elif available["ocr_text"]:
                mapped.append("ocr_text")
        normalized["evidence_fields"] = mapped[:3]
    elif normalized.get("activity") not in {None, "", "unknown"}:
        if available["window_title"]:
            normalized["evidence_fields"] = ["window_title"]
        elif available["ocr_text"]:
            normalized["evidence_fields"] = ["ocr_text"]
        else:
            normalized["evidence_fields"] = []
    elif normalized.get("activity") == "unknown":
        normalized["evidence_fields"] = []

    for key in ("secondary_category", "learning_mode", "topic", "reason"):
        if key in payload and key in _ALLOWED_MODEL_KEYS and isinstance(payload[key], str):
            normalized[key] = payload[key]

    return normalized


class ActivityIntelligenceController(QObject):
    """Run rule-first classification and analysis outside the Qt UI thread."""

    runtime_status_changed = Signal(object)
    inference_status_changed = Signal(object)
    insights_updated = Signal(object)
    pet_event_requested = Signal(object)
    classification_completed = Signal(int, object)
    error_occurred = Signal(str)

    def __init__(
        self,
        database_path: Path,
        preferences: LocalAISettings | None = None,
        *,
        provider: LocalAIProvider | None = None,
        provider_manager: AIProviderManager | None = None,
        classifier: ActivityClassifier | None = None,
        analyzer: ProductivityAnalyzer | None = None,
        memory_probe: Callable[[], int | None] = available_system_memory_bytes,
        queue_limit: int = _MAX_QUEUE_SIZE,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        if queue_limit <= 0:
            raise ValueError("Classification queue limit must be positive.")
        self._store = ActivityStore(database_path)
        self._preferences = preferences or LocalAISettings()
        self._preferences_lock = threading.Lock()
        self._inference_revision = 0
        self._provider = provider or LocalAIProvider()
        self._classifier = classifier or ActivityClassifier()
        self._analyzer = analyzer or ProductivityAnalyzer(self._preferences.confidence_threshold)
        self._memory_probe = memory_probe
        if provider_manager is not None:
            self._provider_manager: AIProviderManager | None = provider_manager
        elif is_ai_provider(self._provider):
            self._provider_manager = AIProviderManager(
                policy=self._preferences.to_provider_policy(),
                hardware_probe=lambda: HardwareSnapshot(
                    total_ram_bytes=None,
                    available_ram_bytes=self._memory_probe(),
                ),
                providers=(self._provider,),
            )
        else:
            self._provider_manager = None
        self._queue: queue.Queue[tuple[int, ActivityObservation]] = queue.Queue(maxsize=queue_limit)
        self._submission_lock = threading.Lock()
        self._monitoring_enabled = threading.Event()
        self._stop_requested = threading.Event()
        self._refresh_requested = threading.Event()
        self._reset_context_requested = threading.Event()
        self._status_lock = threading.Lock()
        self._runtime_status = RuntimeStatus(
            available=False,
            error="Ollama status has not been checked.",
        )
        self._inference_status = InferenceStatus(
            state="disabled" if not self._preferences.local_ai_enabled else "unavailable",
            reason=(
                "Disabled in settings (using rule-based classification)."
                if not self._preferences.local_ai_enabled
                else "Ollama status has not been checked yet."
            ),
            model_name=self._preferences.model_name,
            provider_available=False,
        )
        self._previous: ClassifiedObservation | None = None
        self._classification_cache: dict[
            str,
            tuple[float, ActivityClassification],
        ] = {}
        self._next_inference_at = 0.0
        self._memory_warning_reported = False
        self._effective_ollama_model: str | None = None
        self._skipped_count = 0
        self._failure_count = 0
        self._success_count = 0
        self._last_classification_ms = 0.0
        self._last_skip_was_transient = False
        self._ever_had_provider_failure = False
        self._next_recovery_check_at = 0.0
        self._thread = threading.Thread(
            target=self._run,
            name="PawsActivityIntelligence",
            daemon=True,
        )

    @property
    def last_classification_ms(self) -> float:
        return self._last_classification_ms

    @property
    def provider(self) -> LocalAIProvider:
        return self._provider

    @property
    def provider_manager(self) -> AIProviderManager | None:
        return self._provider_manager

    @property
    def runtime_status(self) -> RuntimeStatus:
        with self._status_lock:
            return self._runtime_status

    @property
    def inference_status(self) -> InferenceStatus:
        with self._status_lock:
            return self._inference_status

    def _set_inference_status(
        self,
        *,
        state: str,
        reason: str,
        model_name: str,
        provider_available: bool,
        last_skip_reason: str | None = None,
        last_error: str | None = None,
        available_memory_bytes: int | None = None,
        required_memory_bytes: int | None = None,
        connection_state: str | None = None,
        model_loaded: bool | None = None,
        last_success_at: str | None = None,
        banner_message: str | None = None,
    ) -> None:
        with self._status_lock:
            prev = self._inference_status
            updated = InferenceStatus(
                state=state,
                reason=reason,
                model_name=model_name,
                provider_available=provider_available,
                last_skip_reason=(
                    prev.last_skip_reason if last_skip_reason is None else last_skip_reason
                ),
                last_error=prev.last_error if last_error is None else last_error,
                available_memory_bytes=(
                    prev.available_memory_bytes
                    if available_memory_bytes is None
                    else available_memory_bytes
                ),
                required_memory_bytes=(
                    prev.required_memory_bytes
                    if required_memory_bytes is None
                    else required_memory_bytes
                ),
                skipped_count=self._skipped_count,
                failure_count=self._failure_count,
                success_count=self._success_count,
                connection_state=(
                    prev.connection_state if connection_state is None else connection_state
                ),
                model_loaded=prev.model_loaded if model_loaded is None else model_loaded,
                last_success_at=(
                    prev.last_success_at if last_success_at is None else last_success_at
                ),
                banner_message=(prev.banner_message if banner_message is None else banner_message),
            )
            self._inference_status = updated
        self.inference_status_changed.emit(updated)

    def _detect_local_hardware(self) -> HardwareSnapshot:
        if self._memory_probe is available_system_memory_bytes:
            return detect_hardware(include_gpu=True)
        return HardwareSnapshot(
            total_ram_bytes=None,
            available_ram_bytes=self._memory_probe(),
        )

    def _is_model_loaded(self, model_name: str, status: RuntimeStatus) -> bool:
        return any(loaded.name == model_name for loaded in status.loaded_models)

    def _select_fitting_ollama_model(
        self,
        preferred_name: str,
        status: RuntimeStatus,
        hardware: HardwareSnapshot,
    ) -> tuple[LocalModel, ModelSuitability | None] | None:
        candidates = sorted(
            (m for m in status.models if m.name != preferred_name),
            key=lambda m: m.size_bytes or 0,
            reverse=True,
        )
        for candidate in candidates:
            if self._is_model_loaded(candidate.name, status):
                return candidate, None
            suit = assess_local_model_suitability(
                ModelInfo(name=candidate.name, size_bytes=candidate.size_bytes, local=True),
                hardware,
                safety_reserve_bytes=_MODEL_MEMORY_RESERVE_BYTES,
            )
            if suit.eligible:
                return candidate, suit
        return None

    def _sync_inference_readiness(
        self,
        preferences: LocalAISettings,
        status: RuntimeStatus,
    ) -> None:
        if not preferences.local_ai_enabled:
            self._set_inference_status(
                state="disabled",
                reason="Disabled in settings (using rule-based classification).",
                model_name=preferences.model_name,
                provider_available=status.available,
            )
            return
        active_provider_id = preferences.provider_id.strip().lower()
        if self._provider_manager is not None and active_provider_id != "ollama":
            try:
                active_provider = self._provider_manager.validate_provider_access(
                    active_provider_id
                )
            except PrivacyPolicyError as error:
                self._set_inference_status(
                    state="cloud_blocked",
                    reason=str(error),
                    model_name=preferences.model_name,
                    provider_available=False,
                    last_skip_reason="cloud_blocked",
                )
                return
            except AuthenticationError as error:
                self._set_inference_status(
                    state="auth_failed",
                    reason=str(error),
                    model_name=preferences.model_name,
                    provider_available=False,
                    last_skip_reason="auth_failed",
                )
                return
            except AIProviderError as error:
                self._set_inference_status(
                    state="unavailable",
                    reason=str(error),
                    model_name=preferences.model_name,
                    provider_available=False,
                    last_skip_reason="provider_unavailable",
                )
                return
            if not status.available:
                self._set_inference_status(
                    state="unavailable",
                    reason=status.error or f"Provider '{active_provider_id}' is not reachable.",
                    model_name=preferences.model_name,
                    provider_available=False,
                )
                return
            if not active_provider.capabilities.local_execution:
                self._set_inference_status(
                    state="ready",
                    reason=(
                        f"Ready with cloud provider '{active_provider_id}' "
                        f"({preferences.model_name})."
                    ),
                    model_name=preferences.model_name,
                    provider_available=True,
                )
                return
        if not status.available:
            self._set_inference_status(
                state="unavailable",
                reason=status.error or "Local Ollama runtime is not reachable.",
                model_name=preferences.model_name,
                provider_available=False,
            )
            return
        model = next(
            (item for item in status.models if item.name == preferences.model_name),
            None,
        )
        if model is None:
            installed = ", ".join(m.name for m in status.models) or "none"
            self._set_inference_status(
                state="model_missing",
                reason=(
                    f"Model '{preferences.model_name}' is not installed (installed: {installed})."
                ),
                model_name=preferences.model_name,
                provider_available=True,
                last_skip_reason="model_missing",
            )
            return
        if self._is_model_loaded(model.name, status):
            self._effective_ollama_model = model.name
            self._set_inference_status(
                state="ready",
                reason=f"Ready — '{model.name}' is already loaded in Ollama.",
                model_name=model.name,
                provider_available=True,
                model_loaded=True,
            )
            return
        hardware = self._detect_local_hardware()
        suitability = assess_local_model_suitability(
            ModelInfo(name=model.name, size_bytes=model.size_bytes, local=True),
            hardware,
            safety_reserve_bytes=_MODEL_MEMORY_RESERVE_BYTES,
        )
        if not suitability.eligible:
            fallback_match = self._select_fitting_ollama_model(model.name, status, hardware)
            if fallback_match is not None:
                fb_model, fb_suit = fallback_match
                self._effective_ollama_model = fb_model.name
                detail = fb_suit.reason if fb_suit is not None else "already loaded in Ollama"
                self._set_inference_status(
                    state="ready",
                    reason=(
                        f"Ready with '{fb_model.name}' (auto-selected because "
                        f"'{model.name}' needs more free memory; {detail})"
                    ),
                    model_name=fb_model.name,
                    provider_available=True,
                    available_memory_bytes=(
                        fb_suit.available_ram_bytes if fb_suit is not None else None
                    ),
                    required_memory_bytes=(
                        fb_suit.required_ram_bytes if fb_suit is not None else None
                    ),
                    model_loaded=(True if fb_suit is None else None),
                )
                return
            self._effective_ollama_model = None
            reason = (
                suitability.reason
                + " Tip: switch to a free cloud provider (Gemini, Groq, or OpenRouter) "
                "in AI provider settings."
            )
            self._set_inference_status(
                state="insufficient_memory",
                reason=reason,
                model_name=model.name,
                provider_available=True,
                last_skip_reason=suitability.reason_code,
                available_memory_bytes=suitability.available_ram_bytes,
                required_memory_bytes=suitability.required_ram_bytes,
            )
            return
        self._effective_ollama_model = model.name
        self._set_inference_status(
            state="ready",
            reason=suitability.reason,
            model_name=model.name,
            provider_available=True,
            available_memory_bytes=suitability.available_ram_bytes,
            required_memory_bytes=suitability.required_ram_bytes,
        )

    def start_background(self) -> None:
        if self._thread.ident is None:
            self._thread.start()

    def set_monitoring_enabled(self, enabled: bool) -> None:
        with self._submission_lock:
            if enabled:
                if self._stop_requested.is_set():
                    return
                self._monitoring_enabled.set()
                self.start_background()
            else:
                self._monitoring_enabled.clear()
                self._discard_pending_observations()
                self._reset_context_requested.set()
        if not enabled:
            self._provider.cancel_current_request()
            if self._provider_manager is not None:
                self._provider_manager.cancel_current_request()

    def submit_observation(
        self,
        observation_id: int,
        observation: ActivityObservation,
    ) -> bool:
        with self._submission_lock:
            if not self._monitoring_enabled.is_set() or self._stop_requested.is_set():
                return False
            self.start_background()
            try:
                self._queue.put_nowait((observation_id, observation))
            except queue.Full:
                logger.warning(
                    "Activity classification queue is full; observation %s remains unclassified.",
                    observation_id,
                )
                self.error_occurred.emit(
                    "Activity classification queue is full; this observation was left unclassified."
                )
                return False
        return True

    def update_preferences(self, preferences: LocalAISettings) -> None:
        with self._preferences_lock:
            previous = self._preferences
            self._preferences = preferences
            endpoints_changed = (
                previous.ollama_base_url != preferences.ollama_base_url
                or previous.lmstudio_base_url != preferences.lmstudio_base_url
                or previous.llamacpp_base_url != preferences.llamacpp_base_url
                or previous.custom_base_url != preferences.custom_base_url
                or previous.custom_local_execution != preferences.custom_local_execution
            )
            inference_settings_changed = (
                previous.local_ai_enabled != preferences.local_ai_enabled
                or previous.model_name != preferences.model_name
                or previous.provider_id != preferences.provider_id
                or previous.fallback_provider_id != preferences.fallback_provider_id
                or previous.fallback_model_name != preferences.fallback_model_name
                or previous.local_only_mode != preferences.local_only_mode
                or previous.cloud_consent_granted != preferences.cloud_consent_granted
                or previous.allow_local_to_cloud_fallback
                != preferences.allow_local_to_cloud_fallback
                or endpoints_changed
                or previous.ocr_classification_enabled != preferences.ocr_classification_enabled
                or previous.confidence_threshold != preferences.confidence_threshold
            )
            if inference_settings_changed:
                self._inference_revision += 1
                self._reset_context_requested.set()
        if self._provider_manager is not None:
            if endpoints_changed:
                register_builtin_providers(
                    self._provider_manager,
                    preferences,
                    ollama_provider=(
                        self._provider
                        if previous.ollama_base_url == preferences.ollama_base_url
                        and is_ai_provider(self._provider)
                        else None
                    ),
                )
            self._provider_manager.update_policy(preferences.to_provider_policy())
        if inference_settings_changed:
            self._provider.cancel_current_request()
            if self._provider_manager is not None:
                self._provider_manager.cancel_current_request()
            self._refresh_requested.set()
        if (
            previous.confidence_threshold != preferences.confidence_threshold
            or previous.activity_insights_enabled != preferences.activity_insights_enabled
        ):
            self._reset_context_requested.set()
        self._sync_inference_readiness(preferences, self.runtime_status)

    def refresh_runtime(self) -> None:
        self.start_background()
        self._refresh_requested.set()

    def shutdown(self, timeout_seconds: float = 5.0) -> None:
        with self._submission_lock:
            self._monitoring_enabled.clear()
            self._stop_requested.set()
            self._discard_pending_observations()
            self._reset_context_requested.set()
        self._provider.cancel_current_request()
        if self._provider_manager is not None:
            self._provider_manager.cancel_current_request()
        if self._thread.ident is not None:
            self._thread.join(timeout_seconds)
            if self._thread.is_alive():
                logger.warning("Activity intelligence is still stopping after cancellation.")
            else:
                self._reset_transient_context()
        else:
            self._reset_transient_context()

    def _run(self) -> None:
        self._refresh_runtime_status()
        self._next_recovery_check_at = time.monotonic() + _RECOVERY_CHECK_INTERVAL_SECONDS
        next_prune_at = 0.0
        while not self._stop_requested.is_set():
            if self._reset_context_requested.is_set():
                self._reset_transient_context()
            monotonic_now = time.monotonic()
            if monotonic_now >= next_prune_at:
                self._prune_transient_context()
                next_prune_at = monotonic_now + 30.0
            prefs_now, _ = self._preferences_snapshot()
            if (
                prefs_now.local_ai_enabled
                and monotonic_now >= self._next_recovery_check_at
                and self.inference_status.state
                in {
                    "unavailable",
                    "failed",
                    "circuit_open",
                    "insufficient_memory",
                    "model_missing",
                    "auth_failed",
                }
            ):
                self._next_recovery_check_at = monotonic_now + _RECOVERY_CHECK_INTERVAL_SECONDS
                self._refresh_runtime_status()
            if self._refresh_requested.is_set():
                self._refresh_requested.clear()
                self._refresh_runtime_status()
                continue
            try:
                observation_id, observation = self._queue.get(timeout=0.25)
            except queue.Empty:
                continue
            try:
                if self._monitoring_enabled.is_set() and not self._stop_requested.is_set():
                    try:
                        self._process_observation(observation_id, observation)
                    except (
                        LocalAIError,
                        OSError,
                        RuntimeError,
                        sqlite3.Error,
                        TypeError,
                        ValueError,
                    ) as error:
                        logger.exception(
                            "Activity intelligence failed for observation %s.",
                            observation_id,
                        )
                        self.error_occurred.emit(
                            f"Activity intelligence failed: {type(error).__name__}."
                        )
            finally:
                self._queue.task_done()

    def _refresh_runtime_status(self) -> None:
        preferences, _ = self._preferences_snapshot()
        active_provider_id = preferences.provider_id.strip().lower()
        try:
            if self._provider_manager is not None and active_provider_id != "ollama":
                health = self._provider_manager.check_health(active_provider_id)
                status = RuntimeStatus(
                    available=health.available,
                    version=health.version,
                    models=tuple(
                        LocalModel(
                            name=model.name,
                            size_bytes=model.size_bytes or 0,
                            digest=model.digest,
                            modified_at=model.modified_at,
                        )
                        for model in health.models
                    ),
                    error=health.error,
                )
            else:
                status = self._provider.check_runtime()
        except (AIProviderError, LocalAIError, OSError, TypeError, ValueError) as error:
            logger.warning(
                "AI provider runtime discovery failed (%s).",
                type(error).__name__,
            )
            status = RuntimeStatus(
                available=False,
                error=f"Provider discovery failed: {type(error).__name__}.",
            )
        with self._status_lock:
            self._runtime_status = status
        self._next_recovery_check_at = time.monotonic() + _RECOVERY_CHECK_INTERVAL_SECONDS
        self.runtime_status_changed.emit(status)
        self._sync_inference_readiness(preferences, status)
        if status.available:
            logger.info(
                "AI provider '%s' available; discovered %d model(s).",
                active_provider_id,
                len(status.models),
            )
        else:
            logger.info(
                "AI provider '%s' unavailable: %s",
                active_provider_id,
                status.error,
            )

    def _process_observation(
        self,
        observation_id: int,
        observation: ActivityObservation,
    ) -> None:
        started_at = time.perf_counter()
        preferences, inference_revision = self._preferences_snapshot()
        classification_observation = (
            observation
            if preferences.ocr_classification_enabled
            else replace(observation, ocr_text=None)
        )
        fingerprint = self._fingerprint(classification_observation)
        cached = self._get_cached(fingerprint)
        self._last_skip_was_transient = False
        if cached is not None:
            result = cached
        else:
            result = self._classifier.classify_rules(
                classification_observation,
                self._previous,
                use_ocr=preferences.ocr_classification_enabled,
            )
            if (
                result.category is ActivityCategory.UNKNOWN
                or result.confidence < preferences.confidence_threshold
            ):
                result = self._try_local_model(
                    classification_observation,
                    result,
                    preferences,
                    inference_revision,
                )
            # Never poison the 10-minute cache with UNKNOWN caused by transient skip/failure.
            if not self._last_skip_was_transient:
                self._cache_result(fingerprint, result)

        current_preferences, current_revision = self._preferences_snapshot()
        if current_revision != inference_revision:
            classification_observation = (
                observation
                if current_preferences.ocr_classification_enabled
                else replace(observation, ocr_text=None)
            )
            result = self._classifier.classify_rules(
                classification_observation,
                self._previous,
                use_ocr=current_preferences.ocr_classification_enabled,
            )
            self._cache_result(
                self._fingerprint(classification_observation),
                result,
            )
        preferences = current_preferences
        if not self._monitoring_enabled.is_set() or self._stop_requested.is_set():
            return
        try:
            stored = self._store.update_classification(
                observation_id,
                result.category.value,
                result.confidence,
                source=result.source.value,
                reason=result.reason,
                evidence=result.evidence,
                secondary_category=result.secondary_category,
                learning_mode=result.learning_mode,
                topic=result.topic,
                domain=result.domain or observation.domain,
                activity_label=result.activity_label,
            )
        except (OSError, sqlite3.Error, ValueError) as error:
            logger.exception(
                "Could not persist activity classification for observation %s.",
                observation_id,
            )
            self.error_occurred.emit(
                f"Activity classification could not be saved: {type(error).__name__}."
            )
            return
        if not stored:
            logger.debug(
                "Observation %s expired before classification completed.",
                observation_id,
            )
            return

        self._last_classification_ms = (time.perf_counter() - started_at) * 1000.0
        logger.debug(
            "intelligence stage=classification source=%s duration_ms=%.1f",
            result.source.value,
            self._last_classification_ms,
        )
        self._previous = ClassifiedObservation(classification_observation, result)
        self.classification_completed.emit(observation_id, result)
        if (
            preferences.activity_insights_enabled
            and self._monitoring_enabled.is_set()
            and not self._stop_requested.is_set()
        ):
            insights, pet_events = self._analyzer.observe(
                classification_observation,
                result,
            )
            self.insights_updated.emit(insights)
            for event in pet_events:
                if not self._monitoring_enabled.is_set() or self._stop_requested.is_set():
                    break
                self.pet_event_requested.emit(event)

    def _try_local_model(
        self,
        observation: ActivityObservation,
        fallback: ActivityClassification,
        preferences: LocalAISettings,
        inference_revision: int,
    ) -> ActivityClassification:
        if not preferences.local_ai_enabled:
            self._set_inference_status(
                state="disabled",
                reason="Disabled in settings (using rule-based classification).",
                model_name=preferences.model_name,
                provider_available=self.runtime_status.available,
            )
            return fallback
        if observation.is_idle or observation.ocr_suppressed_sensitive:
            self._skipped_count += 1
            reason = "observation_idle" if observation.is_idle else "ocr_suppressed_sensitive"
            self._set_inference_status(
                state="ready" if self.runtime_status.available else "unavailable",
                reason=f"Skipped local inference ({reason}); rule result retained.",
                model_name=preferences.model_name,
                provider_available=self.runtime_status.available,
                last_skip_reason=reason,
            )
            return fallback
        if time.monotonic() < self._next_inference_at:
            self._skipped_count += 1
            self._last_skip_was_transient = True
            self._set_inference_status(
                state="rate_limited",
                reason="Waiting for inference interval; rule result retained.",
                model_name=preferences.model_name,
                provider_available=self.runtime_status.available,
                last_skip_reason="rate_limited",
            )
            return fallback

        status = self.runtime_status
        active_provider_id = preferences.provider_id.strip().lower()
        is_ollama = active_provider_id == "ollama"
        effective_model_name = preferences.model_name
        if is_ollama:
            if not status.available:
                self._skipped_count += 1
                self._last_skip_was_transient = True
                self._ever_had_provider_failure = True
                self._set_inference_status(
                    state="unavailable",
                    reason=status.error or "Local Ollama runtime is not reachable.",
                    model_name=preferences.model_name,
                    provider_available=False,
                    last_skip_reason="provider_unavailable",
                    connection_state="disconnected",
                    model_loaded=False,
                    banner_message=BANNER_AI_UNAVAILABLE,
                )
                return fallback
            model = next(
                (item for item in status.models if item.name == preferences.model_name),
                None,
            )
            if model is None:
                self._skipped_count += 1
                installed = ", ".join(m.name for m in status.models) or "none"
                logger.warning(
                    "Skipping local inference: model '%s' is not installed (installed: %s).",
                    preferences.model_name,
                    installed,
                )
                self._set_inference_status(
                    state="model_missing",
                    reason=(
                        f"Model '{preferences.model_name}' is not installed "
                        f"(installed: {installed})."
                    ),
                    model_name=preferences.model_name,
                    provider_available=True,
                    last_skip_reason="model_missing",
                )
                return fallback
            if not self._has_memory_headroom(model):
                alt = self._select_fitting_ollama_model(
                    model.name,
                    status,
                    self._detect_local_hardware(),
                )
                if alt is None:
                    return fallback
                effective_model_name = alt[0].name
                self._effective_ollama_model = effective_model_name
                self._memory_warning_reported = False
            else:
                self._effective_ollama_model = model.name

        self._next_inference_at = time.monotonic() + preferences.inference_interval_seconds
        structured_input = self._classifier.model_input(
            observation,
            self._previous,
            use_ocr=preferences.ocr_classification_enabled,
        )
        try:
            system_prompt = (
                "You are a privacy-preserving activity classifier. "
                "Classify only the bounded local fields supplied by the "
                "user message; do not request external services, access "
                "files, or execute commands."
            )
            user_prompt = self._classifier.prompt_for_model(structured_input)
            request_guard = lambda: self._inference_settings_are_current(  # noqa: E731
                preferences,
                inference_revision,
            )
            if self._provider_manager is not None:
                ai_response = self._provider_manager.generate(
                    AIRequest(
                        model=effective_model_name,
                        system_prompt=system_prompt,
                        user_prompt=user_prompt,
                        response_format="json",
                    ),
                    request_guard=request_guard,
                    check_resources=not is_ollama,
                )
                response_payload = ai_response.parsed_json or {}
                latency_seconds = ai_response.latency_seconds
            else:
                legacy_response = self._provider.chat_json(
                    effective_model_name,
                    system_prompt,
                    user_prompt,
                    request_guard=request_guard,
                )
                response_payload = legacy_response.result
                latency_seconds = legacy_response.latency_seconds
            active_prov = (
                self._provider_manager.get_provider(active_provider_id)
                if self._provider_manager is not None
                else None
            )
            model_source = (
                ClassificationSource.CLOUD_MODEL
                if active_prov is not None and not active_prov.capabilities.local_execution
                else ClassificationSource.LOCAL_MODEL
            )
            normalized_payload = _normalize_provider_payload(
                response_payload,
                observation,
                use_ocr=preferences.ocr_classification_enabled,
            )
            result = self._classifier.from_model_response(
                normalized_payload,
                observation,
                confidence_threshold=preferences.confidence_threshold,
                use_ocr=preferences.ocr_classification_enabled,
                source=model_source,
            )
            if (
                result.category is ActivityCategory.UNKNOWN
                and fallback.category is not ActivityCategory.UNKNOWN
            ):
                result = fallback
            self._success_count += 1
            rel_state = (
                self._provider_manager.reliability_state(active_provider_id)
                if self._provider_manager is not None
                else None
            )
            restored_banner = BANNER_AI_RESTORED if self._ever_had_provider_failure else ""
            self._ever_had_provider_failure = False
            self._set_inference_status(
                state="active",
                reason=(
                    f"Classified via '{active_provider_id}/{effective_model_name}' "
                    f"in {latency_seconds:.2f}s."
                ),
                model_name=effective_model_name,
                provider_available=True,
                last_error="",
                connection_state="connected",
                model_loaded=True,
                last_success_at=(rel_state.last_success_at if rel_state is not None else ""),
                banner_message=restored_banner,
            )
            logger.info(
                "AI activity classification completed via '%s' in %.2f seconds.",
                active_provider_id,
                latency_seconds,
            )
            return result
        except (InferenceCancelled, RequestCancelledError):
            logger.info("AI activity inference was cancelled.")
            return fallback
        except (InvalidClassification, AIProviderError, LocalAIError) as error:
            if isinstance(error, PrivacyPolicyError):
                state = "cloud_blocked"
                self._skipped_count += 1
                skip_reason: str | None = "cloud_blocked"
            elif isinstance(error, AuthenticationError):
                state = "auth_failed"
                self._failure_count += 1
                skip_reason = "auth_failed"
            elif isinstance(error, InsufficientResourceError):
                state = "insufficient_memory"
                self._skipped_count += 1
                skip_reason = "insufficient_memory"
            elif isinstance(error, ModelNotFoundError):
                state = "model_missing"
                self._skipped_count += 1
                skip_reason = "model_missing"
            else:
                state = "failed"
                self._failure_count += 1
                self._last_skip_was_transient = True
                self._ever_had_provider_failure = True
                skip_reason = None
            rel_state = (
                self._provider_manager.reliability_state(active_provider_id)
                if self._provider_manager is not None
                else None
            )
            conn_state = (
                rel_state.connection_state
                if rel_state is not None and rel_state.connection_state != "unknown"
                else ("degraded" if state == "failed" else None)
            )
            self._set_inference_status(
                state=state,
                reason=(
                    f"{error} Rule-based classification remains active."
                    if isinstance(
                        error,
                        (
                            PrivacyPolicyError,
                            AuthenticationError,
                            InsufficientResourceError,
                            ModelNotFoundError,
                        ),
                    )
                    else (
                        f"Inference failed ({type(error).__name__}); "
                        "rule-based classification remains active."
                    )
                ),
                model_name=preferences.model_name,
                provider_available=status.available,
                last_skip_reason=skip_reason,
                last_error=f"{type(error).__name__}: {error}",
                connection_state=conn_state,
                banner_message=(BANNER_AI_UNAVAILABLE if state == "failed" else None),
            )
            logger.warning(
                "AI activity inference failed (%s); retaining rule result.",
                type(error).__name__,
            )
            self.error_occurred.emit(
                "AI activity inference failed: "
                f"{type(error).__name__}; rule-based classification remains active."
            )
            return fallback

    def _has_memory_headroom(self, model: LocalModel) -> bool:
        if self._is_model_loaded(model.name, self.runtime_status):
            self._memory_warning_reported = False
            return True
        suitability = assess_local_model_suitability(
            ModelInfo(name=model.name, size_bytes=model.size_bytes, local=True),
            self._detect_local_hardware(),
            safety_reserve_bytes=_MODEL_MEMORY_RESERVE_BYTES,
        )
        if suitability.eligible:
            self._memory_warning_reported = False
            return True
        avail_gib = (
            f"{suitability.available_ram_bytes / (1024**3):.1f} GiB"
            if suitability.available_ram_bytes is not None
            else "unknown"
        )
        req_gib = (
            f"{suitability.required_ram_bytes / (1024**3):.1f} GiB"
            if suitability.required_ram_bytes is not None
            else "unknown"
        )
        self._skipped_count += 1
        self._set_inference_status(
            state="insufficient_memory",
            reason=suitability.reason,
            model_name=model.name,
            provider_available=self.runtime_status.available,
            last_skip_reason=suitability.reason_code,
            available_memory_bytes=suitability.available_ram_bytes,
            required_memory_bytes=suitability.required_ram_bytes,
        )
        if not self._memory_warning_reported:
            self._memory_warning_reported = True
            logger.warning(
                "Skipping local inference for model '%s' because available system "
                "memory (%s) is below the conservative requirement (%s).",
                model.name,
                avail_gib,
                req_gib,
            )
            self.error_occurred.emit(
                "Local inference is paused because the selected model does not "
                "have sufficient free system memory; rule-based classification "
                "remains active."
            )
        return False

    def _preferences_snapshot(self) -> tuple[LocalAISettings, int]:
        with self._preferences_lock:
            return self._preferences, self._inference_revision

    def _reset_transient_context(self) -> None:
        self._reset_context_requested.clear()
        self._previous = None
        self._classification_cache.clear()
        preferences, _ = self._preferences_snapshot()
        self._analyzer = ProductivityAnalyzer(preferences.confidence_threshold)

    def _prune_transient_context(self) -> None:
        now = time.monotonic()
        if self._previous is not None:
            elapsed = time.time() - self._previous.observation.observed_at.timestamp()
            if elapsed > 120 or elapsed < 0:
                self._previous = None
        expired = [
            key for key, (expires_at, _) in self._classification_cache.items() if expires_at <= now
        ]
        for key in expired:
            self._classification_cache.pop(key, None)
        self._analyzer.prune(datetime.now().astimezone())

    def _inference_settings_are_current(
        self,
        preferences: LocalAISettings,
        revision: int,
    ) -> bool:
        with self._preferences_lock:
            return (
                self._inference_revision == revision
                and self._monitoring_enabled.is_set()
                and not self._stop_requested.is_set()
                and self._preferences.local_ai_enabled
                and self._preferences.model_name == preferences.model_name
                and self._preferences.ocr_classification_enabled
                == preferences.ocr_classification_enabled
                and self._preferences.confidence_threshold == preferences.confidence_threshold
            )

    def _get_cached(self, fingerprint: str) -> ActivityClassification | None:
        now = time.monotonic()
        entry = self._classification_cache.get(fingerprint)
        if entry is None:
            return None
        expires_at, classification = entry
        if expires_at <= now:
            self._classification_cache.pop(fingerprint, None)
            return None
        return classification

    def _cache_result(
        self,
        fingerprint: str,
        classification: ActivityClassification,
    ) -> None:
        now = time.monotonic()
        expired = [
            key for key, (expires_at, _) in self._classification_cache.items() if expires_at <= now
        ]
        for key in expired:
            self._classification_cache.pop(key, None)
        if len(self._classification_cache) >= _MAX_CACHE_ENTRIES:
            oldest_key = min(
                self._classification_cache,
                key=lambda key: self._classification_cache[key][0],
            )
            self._classification_cache.pop(oldest_key, None)
        self._classification_cache[fingerprint] = (
            now + _CLASSIFICATION_CACHE_SECONDS,
            classification,
        )

    @staticmethod
    def _fingerprint(observation: ActivityObservation) -> str:
        source = "\0".join(
            (
                observation.application.casefold(),
                observation.domain.casefold(),
                observation.page_title.casefold(),
                observation.window_title.casefold(),
                (observation.ocr_text or "").casefold(),
                str(observation.is_idle),
                str(observation.ocr_suppressed_sensitive),
            )
        )
        return hashlib.sha256(source.encode("utf-8")).hexdigest()

    def _discard_pending_observations(self) -> None:
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                return
            else:
                self._queue.task_done()
