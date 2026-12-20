import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Protocol

from paws_ai.core.diagnostics import log_monitor_stage, run_monitor_stage
from paws_ai.monitoring.browser.models import extract_domain_from_ocr_text
from paws_ai.monitoring.models import ActivityObservation, CapturedFrame, OCRResult, WindowContext
from paws_ai.monitoring.privacy.exclusions import ExclusionPolicy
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
        self._idle_threshold_seconds = idle_threshold_seconds
        self._now = now or (lambda: datetime.now().astimezone())
        self._monotonic = monotonic
        self._last_poll_at: float | None = None
        self._last_context_key: tuple[str, int | None, str, str] | None = None
        self.last_capture_ms: float = 0.0
        self.last_ocr_ms: float = 0.0

    def start(self) -> None:
        starter = getattr(type(self._ocr), "start", None)
        if callable(starter):
            starter(self._ocr)

    def ocr_health(self) -> object | None:
        snapshot = getattr(type(self._ocr), "health_snapshot", None)
        if callable(snapshot):
            result: object = snapshot(self._ocr)
            return result
        return None

    def poll(
        self,
        cancelled: Callable[[], bool] | None = None,
    ) -> PollResult:
        is_cancelled = cancelled or (lambda: False)
        poll_started_at = time.perf_counter()
        monotonic_now = self._monotonic()
        elapsed = (
            0.0 if self._last_poll_at is None else max(0.0, monotonic_now - self._last_poll_at)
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

        active_window = window
        exclusion_reason = run_monitor_stage(
            logger,
            "privacy_exclusion",
            lambda: self._exclusion_policy.exclusion_reason(active_window),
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
        context_key = (
            window.process_name.casefold(),
            window.window_handle,
            (window.page_title or window.window_title).casefold(),
            window.domain.casefold(),
        )
        context_changed = (
            self._last_context_key is not None and context_key != self._last_context_key
        )
        self._last_context_key = context_key

        suppress_fn = getattr(type(self._exclusion_policy), "suppress_ocr_reason", None)
        suppress_ocr_reason = (
            suppress_fn(self._exclusion_policy, window) if callable(suppress_fn) else None
        )
        if suppress_ocr_reason is not None:
            log_monitor_stage(
                logger,
                "capture",
                True,
                error_category="skipped_privacy_ocr",
            )
            log_monitor_stage(
                logger,
                "ocr",
                True,
                error_category="skipped_privacy_ocr",
            )
            observation = self._observation(
                window,
                elapsed,
                is_idle=False,
                screen_changed=context_changed,
                ocr_result=OCRResult(text=None, confidence=0.0, suppressed_sensitive_content=True),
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
                self._scheduler.record_result(context_changed, user_idle=False),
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

        capture_started_at = time.perf_counter()
        frame = run_monitor_stage(
            logger,
            "capture",
            lambda: self._capture.capture(active_window.bounds),
            succeeds=lambda result: result is not None,
            failure_category="frame_unavailable",
        )
        self.last_capture_ms = (time.perf_counter() - capture_started_at) * 1000.0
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
        if screen_changed or context_changed:
            if is_cancelled():
                log_monitor_stage(
                    logger,
                    "ocr",
                    True,
                    error_category="skipped_cancelled",
                )
            else:
                ocr_started_at = time.perf_counter()
                process_cancellable = getattr(type(self._ocr), "process_cancellable", None)
                if callable(process_cancellable):

                    def ocr_call() -> OCRResult:
                        res: OCRResult = process_cancellable(
                            self._ocr,
                            frame,
                            cancelled=is_cancelled,
                        )
                        return res
                else:

                    def ocr_call() -> OCRResult:
                        return self._ocr.process(frame)

                ocr_result = run_monitor_stage(
                    logger,
                    "ocr",
                    ocr_call,
                )
                self.last_ocr_ms = (time.perf_counter() - ocr_started_at) * 1000.0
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

        if (
            not window.domain
            and ocr_result is not None
            and not ocr_result.suppressed_sensitive_content
            and ocr_result.text
        ):
            ocr_domain = extract_domain_from_ocr_text(ocr_result.text)
            if ocr_domain:
                is_excl_fn = getattr(type(self._exclusion_policy), "is_domain_excluded", None)
                if callable(is_excl_fn) and is_excl_fn(self._exclusion_policy, ocr_domain):
                    interval = self._scheduler.record_result(
                        screen_changed=True,
                        user_idle=is_idle or window.is_locked,
                    )
                    log_monitor_stage(
                        logger,
                        "observation_generation",
                        False,
                        error_category="excluded_domain_ocr",
                        processing_duration_ms=(time.perf_counter() - poll_started_at) * 1000,
                    )
                    return PollResult(None, interval)
                window = replace(
                    window,
                    domain=ocr_domain,
                    browser_context_source=window.browser_context_source or "screen_ocr",
                )
                suppress_ocr_after = (
                    suppress_fn(self._exclusion_policy, window) if callable(suppress_fn) else None
                )
                if suppress_ocr_after is not None:
                    ocr_result = OCRResult(
                        text=None,
                        confidence=0.0,
                        suppressed_sensitive_content=True,
                    )

        observation = self._observation(
            window,
            elapsed,
            is_idle=False,
            screen_changed=screen_changed or context_changed,
            ocr_result=ocr_result,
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
            self._scheduler.record_result(screen_changed or context_changed, user_idle=False),
        )

    def close(self) -> None:
        self._last_context_key = None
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
                ocr_result.suppressed_sensitive_content if ocr_result is not None else False
            ),
            process_id=window.process_id or 0,
            domain=window.domain,
            page_title=window.page_title,
            browser_context_source=window.browser_context_source,
        )
