from __future__ import annotations

import logging
import sys
import threading
import time
from datetime import datetime, timedelta
from typing import Callable

from PySide6.QtCore import QObject, Signal

from paws_ai.config import Settings
from paws_ai.monitoring.database import ActivityStore, build_daily_summary
from paws_ai.monitoring.diagnostics import log_monitor_stage
from paws_ai.monitoring.models import ActivityObservation
from paws_ai.monitoring.pipeline import ActivityPipeline
from paws_ai.monitoring.retention import RetentionManager, SummaryGenerator

logger = logging.getLogger(__name__)

PipelineFactory = Callable[[Settings], ActivityPipeline]


def create_default_pipeline(settings: Settings) -> ActivityPipeline:
    from paws_ai.monitoring.capture import MSSScreenCapture
    from paws_ai.monitoring.exclusions import ExclusionPolicy
    from paws_ai.monitoring.idle import WindowsIdleDetector
    from paws_ai.monitoring.ocr import OCRProcessor, PaddleOCRRecognizer
    from paws_ai.monitoring.scheduler import CaptureScheduler
    from paws_ai.monitoring.vision import OpenCVScreenChangeDetector
    from paws_ai.monitoring.windows import WindowsForegroundWindowProvider
    from paws_ai.intelligence.provider import LocalAIProvider

    ai_provider = LocalAIProvider(
        availability_timeout_seconds=2.0,
        inference_timeout_seconds=45.0,
    ) if settings.local_ai_enabled and settings.activity_insights_enabled else None

    return ActivityPipeline(
        window_provider=WindowsForegroundWindowProvider(),
        idle_detector=WindowsIdleDetector(),
        capture=MSSScreenCapture(),
        change_detector=OpenCVScreenChangeDetector(),
        ocr=OCRProcessor(PaddleOCRRecognizer()),
        exclusion_policy=ExclusionPolicy(
            settings.excluded_processes,
            settings.sensitive_title_terms,
        ),
        scheduler=CaptureScheduler(
            settings.capture_interval_seconds,
            settings.max_capture_interval_seconds,
            settings.idle_interval_seconds,
        ),
        idle_threshold_seconds=settings.idle_threshold_seconds,
        ai_provider=ai_provider,
    )


class ActivityMonitoringController(QObject):
    """Expose pause/resume and activity events while keeping work off the UI thread."""

    monitoring_changed = Signal(bool)
    activity_observed = Signal(ActivityObservation)
    observation_saved = Signal(int, ActivityObservation)
    error_occurred = Signal(str)

    def __init__(
        self,
        settings: Settings,
        parent: QObject | None = None,
        pipeline_factory: PipelineFactory = create_default_pipeline,
        summary_generator: SummaryGenerator | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._store = ActivityStore(settings.activity_database_path)
        self._retention = RetentionManager(
            self._store,
            summary_generator=summary_generator or build_daily_summary,
            detail_retention=timedelta(hours=settings.detail_retention_hours),
            summary_retention=timedelta(days=settings.summary_retention_days),
        )
        self._pipeline_factory = pipeline_factory
        self._state_lock = threading.Lock()
        self._requested = threading.Event()
        self._stop_requested = threading.Event()
        self._shutdown_requested = False
        self._wake = threading.Event()
        self._observation_count = 0
        self._thread = threading.Thread(
            target=self._run,
            name="PawsActivityMonitor",
            daemon=True,
        )

    @property
    def is_enabled(self) -> bool:
        return self._requested.is_set()

    def start_background(self) -> None:
        with self._state_lock:
            if self._stop_requested.is_set():
                return
            if self._thread.ident is None:
                self._thread.start()

    def set_enabled(self, enabled: bool) -> None:
        if enabled and sys.platform != "win32":
            raise RuntimeError("Desktop activity monitoring is supported on Windows.")
        with self._state_lock:
            if self._stop_requested.is_set():
                return
            if self.is_enabled == enabled:
                return
            log_monitor_stage(
                logger,
                "monitoring_enabled" if enabled else "monitoring_disabled",
                True,
                observation_count=self._observation_count,
            )
            if enabled:
                if self._thread.ident is None:
                    self._thread.start()
                self._requested.set()
            else:
                self._requested.clear()
            self._wake.set()
        self.monitoring_changed.emit(enabled)

    def shutdown(self, timeout_seconds: float = 5.0) -> None:
        with self._state_lock:
            already_stopping = self._shutdown_requested
            self._shutdown_requested = True
            self._requested.clear()
            self._stop_requested.set()
            self._wake.set()
            thread_started = self._thread.ident is not None
        if thread_started:
            self._thread.join(max(0.0, timeout_seconds))
            if self._thread.is_alive():
                if not already_stopping:
                    log_monitor_stage(
                        logger,
                        "worker_shutdown",
                        False,
                        error_category="worker_still_running",
                        observation_count=self._observation_count,
                    )
            elif not already_stopping:
                log_monitor_stage(
                    logger,
                    "worker_shutdown",
                    True,
                    observation_count=self._observation_count,
                )

    def _run(self) -> None:
        log_monitor_stage(logger, "worker_start", True)
        store_ready = False
        pipeline: ActivityPipeline | None = None
        next_maintenance_at = 0.0
        initialization_started_at = time.perf_counter()
        try:
            self._store.initialize()
            store_ready = True
            log_monitor_stage(
                logger,
                "sqlite_initialize",
                True,
                processing_duration_ms=(
                    time.perf_counter() - initialization_started_at
                )
                * 1000,
            )
        except Exception as error:
            log_monitor_stage(
                logger,
                "sqlite_initialize",
                False,
                error_category=type(error).__name__,
                processing_duration_ms=(
                    time.perf_counter() - initialization_started_at
                )
                * 1000,
            )
            self.error_occurred.emit(
                f"Activity memory initialization failed: {type(error).__name__}."
            )
            next_maintenance_at = time.monotonic() + 60.0

        if store_ready:
            retention_started_at = time.perf_counter()
            try:
                now = datetime.now().astimezone()
                self._retention.recover_unfinished_jobs(now)
                self._retention.run(now)
                log_monitor_stage(
                    logger,
                    "retention_recovery",
                    True,
                    processing_duration_ms=(
                        time.perf_counter() - retention_started_at
                    )
                    * 1000,
                )
                next_maintenance_at = (
                    time.monotonic()
                    + self._retention.seconds_until_next_run(
                        datetime.now().astimezone()
                    )
                )
            except Exception as error:
                log_monitor_stage(
                    logger,
                    "retention_recovery",
                    False,
                    error_category=type(error).__name__,
                    processing_duration_ms=(
                        time.perf_counter() - retention_started_at
                    )
                    * 1000,
                )
                self.error_occurred.emit(
                    f"Activity memory recovery failed: {type(error).__name__}."
                )
                next_maintenance_at = time.monotonic() + 60.0

        while not self._stop_requested.is_set():
            self._wake.clear()
            if self._stop_requested.is_set():
                break

            monotonic_now = time.monotonic()
            if monotonic_now >= next_maintenance_at:
                maintenance_stage = (
                    "sqlite_reinitialize"
                    if not store_ready
                    else "retention_maintenance"
                )
                maintenance_started_at = time.perf_counter()
                try:
                    if not store_ready:
                        self._store.initialize()
                        log_monitor_stage(
                            logger,
                            "sqlite_reinitialize",
                            True,
                            processing_duration_ms=(
                                time.perf_counter() - maintenance_started_at
                            )
                            * 1000,
                        )
                        maintenance_stage = "retention_recovery"
                        maintenance_started_at = time.perf_counter()
                        self._retention.recover_unfinished_jobs(
                            datetime.now().astimezone()
                        )
                        log_monitor_stage(
                            logger,
                            "retention_recovery",
                            True,
                            processing_duration_ms=(
                                time.perf_counter() - maintenance_started_at
                            )
                            * 1000,
                        )
                        store_ready = True
                    now = datetime.now().astimezone()
                    maintenance_stage = "retention_maintenance"
                    maintenance_started_at = time.perf_counter()
                    self._retention.run(now)
                    log_monitor_stage(
                        logger,
                        "retention_maintenance",
                        True,
                        processing_duration_ms=(
                            time.perf_counter() - maintenance_started_at
                        )
                        * 1000,
                    )
                    next_maintenance_at = (
                        time.monotonic()
                        + self._retention.seconds_until_next_run(
                            datetime.now().astimezone()
                        )
                    )
                except Exception as error:
                    log_monitor_stage(
                        logger,
                        maintenance_stage,
                        False,
                        error_category=type(error).__name__,
                        processing_duration_ms=(
                            time.perf_counter() - maintenance_started_at
                        )
                        * 1000,
                    )
                    self.error_occurred.emit(
                        f"Activity retention failed: {type(error).__name__}."
                    )
                    next_maintenance_at = monotonic_now + 3600.0

            if not self._requested.is_set() or not store_ready:
                if pipeline is not None:
                    pipeline.close()
                    pipeline = None
                if self._stop_requested.is_set():
                    break
                wait_seconds = max(0.1, next_maintenance_at - time.monotonic())
                self._wake.wait(wait_seconds)
                continue

            stage = "pipeline_initialization"
            stage_started_at = time.perf_counter()
            try:
                if pipeline is None:
                    pipeline = self._pipeline_factory(self._settings)
                    log_monitor_stage(
                        logger,
                        "pipeline_initialize",
                        True,
                        observation_count=self._observation_count,
                        processing_duration_ms=(
                            time.perf_counter() - stage_started_at
                        )
                        * 1000,
                    )
                stage = "pipeline_poll"
                stage_started_at = time.perf_counter()
                result = pipeline.poll(
                    cancelled=lambda: (
                        self._stop_requested.is_set()
                        or not self._requested.is_set()
                    )
                )
                if (
                    result.observation is not None
                    and self._requested.is_set()
                    and not self._stop_requested.is_set()
                ):
                    stage = "sqlite_persistence"
                    stage_started_at = time.perf_counter()
                    observation_id = self._store.add_observation(result.observation)
                    self._observation_count += 1
                    log_monitor_stage(
                        logger,
                        "sqlite_persistence",
                        True,
                        observation_count=self._observation_count,
                        processing_duration_ms=(
                            time.perf_counter() - stage_started_at
                        )
                        * 1000,
                    )
                    stage = "observation_dispatch"
                    stage_started_at = time.perf_counter()
                    self.observation_saved.emit(
                        observation_id,
                        result.observation,
                    )
                    self.activity_observed.emit(result.observation)
                    log_monitor_stage(
                        logger,
                        "observation_dispatch",
                        True,
                        observation_count=self._observation_count,
                        processing_duration_ms=(
                            time.perf_counter() - stage_started_at
                        )
                        * 1000,
                    )
                if self._stop_requested.is_set():
                    break
                maintenance_wait = max(
                    0.1,
                    next_maintenance_at - time.monotonic(),
                )
                self._wake.wait(
                    min(result.next_interval_seconds, maintenance_wait)
                )
            except Exception as error:
                log_monitor_stage(
                    logger,
                    stage,
                    False,
                    error_category=type(error).__name__,
                    observation_count=self._observation_count,
                    processing_duration_ms=(
                        time.perf_counter() - stage_started_at
                    )
                    * 1000,
                )
                self._requested.clear()
                self.monitoring_changed.emit(False)
                self.error_occurred.emit(
                    f"Monitoring paused: {type(error).__name__}."
                )
                if self._stop_requested.is_set():
                    break
                self._wake.wait(1.0)
            finally:
                if not self._requested.is_set() and pipeline is not None:
                    pipeline.close()
                    pipeline = None

        if pipeline is not None:
            pipeline.close()
