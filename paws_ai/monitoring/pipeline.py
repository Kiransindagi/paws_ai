import logging
import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from dataclasses import replace
from paws_ai.intelligence.provider import LocalAIError, LocalAIProvider
from paws_ai.monitoring.exclusions import ExclusionPolicy
from paws_ai.monitoring.diagnostics import log_monitor_stage, run_monitor_stage
from paws_ai.monitoring.models import ActivityObservation, CapturedFrame, OCRResult, WindowContext
from paws_ai.monitoring.scheduler import CaptureScheduler

logger = logging.getLogger(__name__)


class WindowProvider(Protocol):
    def get_active_window(self) -> WindowContext | None: ...


class IdleDetector(Protocol):
    def idle_seconds(self) -> float: ...


class ScreenCapture(Protocol):
    def capture(
        self,
        window_bounds: tuple[int, int, int, int] | None,
    ) -> CapturedFrame | None: ...

    def close(self) -> None: ...


class ScreenChangeDetector(Protocol):
    def has_significant_change(self, frame: CapturedFrame) -> bool: ...

    def reset(self) -> None: ...


class OCRProcessorProtocol(Protocol):
    def process(self, frame: CapturedFrame) -> OCRResult: ...

    def close(self) -> None: ...


@dataclass(frozen=True)
class PollResult:
    observation: ActivityObservation | None
    next_interval_seconds: float


_VALID_CATEGORIES = frozenset(
    {
        "coding",
        "writing",
        "reading",
        "browsing",
        "administrative",
        "communication",
        "data_entry",
        "analysis",
        "creative",
        "entertainment",
        "unclassified",
    }
)


def _constrain_category(category: str | None) -> str:
    """Map a model-returned category to a valid one, falling back to unclassified."""
    if category is None or category.strip() == "":
        return "unclassified"
    normalized = category.strip().lower()
    if normalized in _VALID_CATEGORIES:
        return normalized
    # If the model returns something close but not exact, still fall back
    return "unclassified"


class ActivityPipeline:
    def __init__(
        self,
        window_provider: WindowProvider,
        idle_detector: IdleDetector,
        capture: ScreenCapture,
        change_detector: ScreenChangeDetector,
        ocr: OCRProcessorProtocol,
        exclusion_policy: ExclusionPolicy,
        scheduler: CaptureScheduler,
        ai_provider: LocalAIProvider | None = None,
        idle_threshold_seconds: float = 120.0,
        now: Callable[[], datetime] | None = None,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        if idle_threshold_seconds <= 0:
            raise ValueError("The idle threshold must be greater than zero.")
        self._window_provider = window_provider
        self._idle_detector = idle_detector
        self._capture = capture
        self._change_detector = change_detector
        self._ocr = ocr
        self._exclusion_policy = exclusion_policy
        self._scheduler = scheduler
        self._ai_provider = ai_provider
        self._idle_threshold_seconds = idle_threshold_seconds
        self._now = now or (lambda: datetime.now().astimezone())
        self._monotonic = monotonic
        self._last_poll_at: float | None = None

    def poll(
        self,
        cancelled: Callable[[], bool] | None = None,
    ) -> PollResult:
        is_cancelled = cancelled or (lambda: False)
        poll_started_at = time.perf_counter()
        monotonic_now = self._monotonic()
        elapsed = (
            0.0
            if self._last_poll_at is None
            else max(0.0, monotonic_now - self._last_poll_at)
        )
        self._last_poll_at = monotonic_now
        idle_seconds = max(
            0.0,
            run_monitor_stage(
                logger,
                "idle_detection",
                self._idle_detector.idle_seconds,
            ),
        )
        is_idle = idle_seconds >= self._idle_threshold_seconds
        window = run_monitor_stage(
            logger,
            "foreground_detection",
            self._window_provider.get_active_window,
            succeeds=lambda result: result is not None,
            failure_category="foreground_unavailable",
        )

        if window is None:
            log_monitor_stage(
                logger,
                "observation_generation",
                False,
                error_category="foreground_unavailable",
                processing_duration_ms=(time.perf_counter() - poll_started_at) * 1000,
            )
            return PollResult(
                None,
                self._scheduler.record_result(False, is_idle),
            )

        exclusion_reason = run_monitor_stage(
            logger,
            "privacy_exclusion",
            lambda: self._exclusion_policy.exclusion_reason(window),
            succeeds=lambda reason: reason is None,
            failure_category="excluded_window",
        )
        if exclusion_reason is not None:
            interval = self._scheduler.record_result(
                screen_changed=True,
                user_idle=is_idle or window.is_locked,
            )
            log_monitor_stage(
                logger,
                "observation_generation",
                False,
                error_category="excluded_window",
                processing_duration_ms=(time.perf_counter() - poll_started_at) * 1000,
            )
            return PollResult(None, interval)

        if is_idle:
            log_monitor_stage(
                logger,
                "capture",
                True,
                error_category="skipped_idle",
            )
            log_monitor_stage(
                logger,
                "ocr",
                True,
                error_category="skipped_idle",
            )
            observation = self._observation(
                window,
                elapsed,
                is_idle=True,
                screen_changed=False,
            )
            log_monitor_stage(
                logger,
                "observation_generation",
                True,
                observation_count=1,
                processing_duration_ms=(time.perf_counter() - poll_started_at) * 1000,
            )
            return PollResult(
                observation,
                self._scheduler.record_result(False, user_idle=True),
            )
        if is_cancelled():
            log_monitor_stage(
                logger,
                "capture",
                False,
                error_category="cancelled",
                processing_duration_ms=(time.perf_counter() - poll_started_at) * 1000,
            )
            return PollResult(None, self._scheduler.next_interval_seconds)

        frame = run_monitor_stage(
            logger,
            "capture",
            lambda: self._capture.capture(window.bounds),
            succeeds=lambda result: result is not None,
            failure_category="frame_unavailable",
        )
        if frame is None:
            log_monitor_stage(
                logger,
                "observation_generation",
                False,
                error_category="frame_unavailable",
                processing_duration_ms=(time.perf_counter() - poll_started_at) * 1000,
            )
            return PollResult(
                None,
                self._scheduler.record_result(False, user_idle=False),
            )

        screen_changed = run_monitor_stage(
            logger,
            "screen_change_detection",
            lambda: self._change_detector.has_significant_change(frame),
        )
        ocr_result: OCRResult | None = None
        if screen_changed:
            if is_cancelled():
                log_monitor_stage(
                    logger,
                    "ocr",
                    True,
                    error_category="skipped_cancelled",
                )
            else:
                ocr_result = run_monitor_stage(
                    logger,
                    "ocr",
                    lambda: self._ocr.process(frame),
                )
        else:
            log_monitor_stage(
                logger,
                "ocr",
                True,
                error_category="screen_unchanged",
            )
        if is_cancelled():
            log_monitor_stage(
                logger,
                "observation_generation",
                False,
                error_category="cancelled",
                processing_duration_ms=(time.perf_counter() - poll_started_at) * 1000,
            )
            return PollResult(None, self._scheduler.next_interval_seconds)

        # Integrate Ollama for AI-powered productivity classification
        ai_category: str | None = None
        ai_confidence: float = 0.0
        if (
            self._ai_provider is not None
            and ocr_result is not None
            and ocr_result.text is not None
            and ocr_result.text.strip()
            and not ocr_result.suppressed_sensitive_content
        ):
            try:
                system_prompt = (
                    "You are a productivity activity classifier. Given OCR text from a user's screen, "
                    "classify the user's activity into exactly one of these categories: "
                    "coding, writing, reading, browsing, administrative, communication, data_entry, "
                    "analysis, creative, entertainment. Return a JSON object with keys "
                    "\"category\" (the exact category name) and \"confidence\" (float 0.0-1.0). "
                    "If the text does not clearly map to any category, return \"unclassified\" with "
                    "confidence 0.0. Do not include any other keys or text."
                )
                response = self._ai_provider.chat_json(
                    model_name="qwen3:0.6b",
                    system_prompt=system_prompt,
                    user_prompt=f"OCR text: {ocr_result.text}",
                )
                result = response.result
                if isinstance(result, dict):
                    raw_category = result.get("category", "unclassified")
                    ai_confidence = float(result.get("confidence", 0.0))
                    if not 0.0 <= ai_confidence <= 1.0:
                        ai_confidence = 0.0
                    ai_category = _constrain_category(raw_category)
                if ai_category is None:
                    ai_category = "unclassified"
            except LocalAIError:
                # Ollama unavailable or returned invalid response — keep rule-based classification
                pass
            except Exception:
                # Any other error — keep rule-based classification
                pass

        observation = self._observation(
            window,
            elapsed,
            is_idle=False,
            screen_changed=screen_changed,
            ocr_result=ocr_result,
        )
        # Override with AI classification if available
        if ai_category is not None:
            observation = replace(
                observation,
                activity_category=ai_category,
                confidence=ai_confidence,
            )
        else:
            # Ensure confidence is set even when AI is disabled
            if observation.confidence == 0.0 and observation.ocr_confidence > 0.0:
                observation = replace(
                    observation,
                    confidence=observation.ocr_confidence,
                )
        log_monitor_stage(
            logger,
            "observation_generation",
            True,
            observation_count=1,
            processing_duration_ms=(time.perf_counter() - poll_started_at) * 1000,
        )
        return PollResult(
            observation,
            self._scheduler.record_result(screen_changed, user_idle=False),
        )

    def close(self) -> None:
        self._capture.close()
        self._change_detector.reset()
        self._ocr.close()

    def _observation(
        self,
        window: WindowContext,
        elapsed: float,
        is_idle: bool,
        screen_changed: bool,
        ocr_result: OCRResult | None = None,
    ) -> ActivityObservation:
        return ActivityObservation(
            observed_at=self._now(),
            application=window.application,
            process_name=window.process_name,
            window_title=window.window_title,
            ocr_text=ocr_result.text if ocr_result is not None else None,
            ocr_confidence=ocr_result.confidence if ocr_result is not None else 0.0,
            duration_seconds=elapsed,
            is_idle=is_idle,
            screen_changed=screen_changed,
            ocr_suppressed_sensitive=(
                ocr_result.suppressed_sensitive_content
                if ocr_result is not None
                else False
            ),
        )
