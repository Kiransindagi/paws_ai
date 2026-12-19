from __future__ import annotations

from dataclasses import replace
import hashlib
import logging
import queue
import sqlite3
import threading
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from paws_ai.intelligence.analyzer import ProductivityAnalyzer
from paws_ai.intelligence.classifier import (
    ActivityClassifier,
    InvalidClassification,
)
from paws_ai.intelligence.models import (
    ActivityCategory,
    ActivityClassification,
    ClassifiedObservation,
)
from paws_ai.intelligence.provider import (
    InferenceCancelled,
    LocalAIError,
    LocalAIProvider,
    LocalModel,
    RuntimeStatus,
    available_system_memory_bytes,
)
from paws_ai.intelligence.settings import LocalAISettings
from paws_ai.monitoring.database import ActivityStore
from paws_ai.monitoring.models import ActivityObservation

logger = logging.getLogger(__name__)

_MAX_QUEUE_SIZE = 32
_CLASSIFICATION_CACHE_SECONDS = 600.0
_MAX_CACHE_ENTRIES = 1_000
_MODEL_MEMORY_RESERVE_BYTES = 1024**3


class ActivityIntelligenceController(QObject):
    """Run rule-first classification and analysis outside the Qt UI thread."""

    runtime_status_changed = Signal(object)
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
        self._analyzer = analyzer or ProductivityAnalyzer(
            self._preferences.confidence_threshold
        )
        self._memory_probe = memory_probe
        self._queue: queue.Queue[tuple[int, ActivityObservation]] = queue.Queue(
            maxsize=queue_limit
        )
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
        self._previous: ClassifiedObservation | None = None
        self._classification_cache: dict[
            str,
            tuple[float, ActivityClassification],
        ] = {}
        self._next_inference_at = 0.0
        self._memory_warning_reported = False
        self._thread = threading.Thread(
            target=self._run,
            name="PawsActivityIntelligence",
            daemon=True,
        )

    @property
    def provider(self) -> LocalAIProvider:
        return self._provider

    @property
    def runtime_status(self) -> RuntimeStatus:
        with self._status_lock:
            return self._runtime_status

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
                    "Activity classification queue is full; observation %s remains "
                    "unclassified.",
                    observation_id,
                )
                self.error_occurred.emit(
                    "Activity classification queue is full; this observation was "
                    "left unclassified."
                )
                return False
        return True

    def update_preferences(self, preferences: LocalAISettings) -> None:
        with self._preferences_lock:
            previous = self._preferences
            self._preferences = preferences
            inference_settings_changed = (
                previous.local_ai_enabled != preferences.local_ai_enabled
                or previous.model_name != preferences.model_name
                or previous.ocr_classification_enabled
                != preferences.ocr_classification_enabled
                or previous.confidence_threshold
                != preferences.confidence_threshold
            )
            if inference_settings_changed:
                self._inference_revision += 1
                self._reset_context_requested.set()
        if inference_settings_changed:
            self._provider.cancel_current_request()
        if (
            previous.confidence_threshold != preferences.confidence_threshold
            or previous.activity_insights_enabled
            != preferences.activity_insights_enabled
        ):
            self._reset_context_requested.set()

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
        if self._thread.ident is not None:
            self._thread.join(timeout_seconds)
            if self._thread.is_alive():
                logger.warning(
                    "Activity intelligence is still stopping after cancellation."
                )
            else:
                self._reset_transient_context()
        else:
            self._reset_transient_context()

    def _run(self) -> None:
        self._refresh_runtime_status()
        next_prune_at = 0.0
        while not self._stop_requested.is_set():
            if self._reset_context_requested.is_set():
                self._reset_transient_context()
            monotonic_now = time.monotonic()
            if monotonic_now >= next_prune_at:
                self._prune_transient_context()
                next_prune_at = monotonic_now + 30.0
            if self._refresh_requested.is_set():
                self._refresh_requested.clear()
                self._refresh_runtime_status()
                continue
            try:
                observation_id, observation = self._queue.get(timeout=0.25)
            except queue.Empty:
                continue
            try:
                if (
                    self._monitoring_enabled.is_set()
                    and not self._stop_requested.is_set()
                ):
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
                            "Activity intelligence failed: "
                            f"{type(error).__name__}."
                        )
            finally:
                self._queue.task_done()

    def _refresh_runtime_status(self) -> None:
        try:
            status = self._provider.check_runtime()
        except (LocalAIError, OSError, TypeError, ValueError) as error:
            logger.warning(
                "Local Ollama runtime discovery failed (%s).",
                type(error).__name__,
            )
            status = RuntimeStatus(
                available=False,
                error=f"Local runtime discovery failed: {type(error).__name__}.",
            )
        with self._status_lock:
            self._runtime_status = status
        self.runtime_status_changed.emit(status)
        if status.available:
            logger.info(
                "Local Ollama runtime available; discovered %d installed models.",
                len(status.models),
            )
        else:
            logger.info("Local Ollama runtime unavailable: %s", status.error)

    def _process_observation(
        self,
        observation_id: int,
        observation: ActivityObservation,
    ) -> None:
        preferences, inference_revision = self._preferences_snapshot()
        classification_observation = (
            observation
            if preferences.ocr_classification_enabled
            else replace(observation, ocr_text=None)
        )
        fingerprint = self._fingerprint(classification_observation)
        cached = self._get_cached(fingerprint)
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
            )
        except (OSError, sqlite3.Error, ValueError) as error:
            logger.exception(
                "Could not persist activity classification for observation %s.",
                observation_id,
            )
            self.error_occurred.emit(
                "Activity classification could not be saved: "
                f"{type(error).__name__}."
            )
            return
        if not stored:
            logger.debug(
                "Observation %s expired before classification completed.",
                observation_id,
            )
            return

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
                if (
                    not self._monitoring_enabled.is_set()
                    or self._stop_requested.is_set()
                ):
                    break
                self.pet_event_requested.emit(event)

    def _try_local_model(
        self,
        observation: ActivityObservation,
        fallback: ActivityClassification,
        preferences: LocalAISettings,
        inference_revision: int,
    ) -> ActivityClassification:
        if (
            not preferences.local_ai_enabled
            or observation.is_idle
            or observation.ocr_suppressed_sensitive
            or time.monotonic() < self._next_inference_at
        ):
            return fallback

        status = self.runtime_status
        model = next(
            (item for item in status.models if item.name == preferences.model_name),
            None,
        )
        if not status.available or model is None:
            return fallback
        if not self._has_memory_headroom(model):
            return fallback

        self._next_inference_at = (
            time.monotonic() + preferences.inference_interval_seconds
        )
        structured_input = self._classifier.model_input(
            observation,
            self._previous,
            use_ocr=preferences.ocr_classification_enabled,
        )
        try:
            response = self._provider.chat_json(
                preferences.model_name,
                (
                    "You are a privacy-preserving activity classifier. "
                    "Classify only the bounded local fields supplied by the "
                    "user message; do not request external services, access "
                    "files, or execute commands."
                ),
                self._classifier.prompt_for_model(structured_input),
                request_guard=lambda: self._inference_settings_are_current(
                    preferences,
                    inference_revision,
                ),
            )
            result = self._classifier.from_model_response(
                response.result,
                observation,
                confidence_threshold=preferences.confidence_threshold,
                use_ocr=preferences.ocr_classification_enabled,
            )
            logger.info(
                "Local activity classification completed in %.2f seconds.",
                response.latency_seconds,
            )
            return result
        except InferenceCancelled:
            logger.info("Local activity inference was cancelled.")
            return fallback
        except (InvalidClassification, LocalAIError) as error:
            logger.warning(
                "Local activity inference failed (%s); retaining rule result.",
                type(error).__name__,
            )
            self.error_occurred.emit(
                "Local activity inference failed: "
                f"{type(error).__name__}; rule-based classification remains active."
            )
            return fallback

    def _has_memory_headroom(self, model: LocalModel) -> bool:
        available = self._memory_probe()
        required = model.size_bytes + _MODEL_MEMORY_RESERVE_BYTES
        if available is not None and available >= required:
            self._memory_warning_reported = False
            return True
        if not self._memory_warning_reported:
            self._memory_warning_reported = True
            logger.warning(
                "Skipping local inference because available system memory is "
                "below the conservative model requirement."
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
        self._analyzer = ProductivityAnalyzer(
            preferences.confidence_threshold
        )

    def _prune_transient_context(self) -> None:
        now = time.monotonic()
        if self._previous is not None:
            elapsed = (
                time.time()
                - self._previous.observation.observed_at.timestamp()
            )
            if elapsed > 120 or elapsed < 0:
                self._previous = None
        expired = [
            key
            for key, (expires_at, _) in self._classification_cache.items()
            if expires_at <= now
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
                and self._preferences.confidence_threshold
                == preferences.confidence_threshold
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
            key
            for key, (expires_at, _) in self._classification_cache.items()
            if expires_at <= now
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
