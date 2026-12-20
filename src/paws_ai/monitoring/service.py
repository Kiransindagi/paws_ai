from __future__ import annotations

import logging
import sys
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta

from PySide6.QtCore import QObject, Signal

from paws_ai.core.config import Settings
from paws_ai.core.diagnostics import log_monitor_stage
from paws_ai.intelligence.summaries.builder import build_daily_summary
from paws_ai.monitoring.models import ActivityObservation, MonitoringHealth
from paws_ai.monitoring.pipeline import ActivityPipeline
from paws_ai.monitoring.privacy.settings import PrivacySettings
from paws_ai.storage.database import ActivityStore
from paws_ai.storage.retention import RetentionManager, SummaryGenerator

logger = logging.getLogger(__name__)

PipelineFactory = Callable[[Settings], ActivityPipeline]


def create_default_pipeline(
    settings: Settings,
    *,
    privacy_settings: PrivacySettings | None = None,
) -> ActivityPipeline:
    from paws_ai.monitoring.browser.detector import BrowserContextDetector
    from paws_ai.monitoring.browser.uia import WindowsUIABrowserReader
    from paws_ai.monitoring.capture.idle import WindowsIdleDetector
    from paws_ai.monitoring.capture.screen import MSSScreenCapture
    from paws_ai.monitoring.capture.vision import OpenCVScreenChangeDetector
    from paws_ai.monitoring.capture.windows import WindowsForegroundWindowProvider
    from paws_ai.monitoring.ocr.processor import OCRProcessor
    from paws_ai.monitoring.ocr.worker import SubprocessOCRRecognizer
    from paws_ai.monitoring.privacy.exclusions import ExclusionPolicy
    from paws_ai.monitoring.scheduler import CaptureScheduler

    priv = privacy_settings or PrivacySettings(
        excluded_processes=settings.excluded_processes,
        excluded_domains=getattr(settings, "excluded_domains", ()),
    )
    uia_reader = WindowsUIABrowserReader() if priv.browser_uia_enabled else None
    browser_detector = BrowserContextDetector(
        uia_reader=uia_reader,
        share_url_path=priv.browser_share_url_path,
    )
    excluded_processes = (
        *settings.excluded_processes,
        *priv.excluded_processes,
    )
    excluded_domains = (
        *getattr(settings, "excluded_domains", ()),
        *priv.excluded_domains,
    )

    return ActivityPipeline(
        window_provider=WindowsForegroundWindowProvider(browser_detector=browser_detector),
        idle_detector=WindowsIdleDetector(),
        capture=MSSScreenCapture(),
        change_detector=OpenCVScreenChangeDetector(),
        ocr=OCRProcessor(SubprocessOCRRecognizer()),
        exclusion_policy=ExclusionPolicy(
            excluded_processes,
            settings.sensitive_title_terms,
            excluded_domains,
            suppress_email_ocr=priv.suppress_email_ocr,
        ),
        scheduler=CaptureScheduler(
            settings.capture_interval_seconds,
            settings.max_capture_interval_seconds,
            settings.idle_interval_seconds,
        ),
        idle_threshold_seconds=settings.idle_threshold_seconds,
    )


class ActivityMonitoringController(QObject):
    """Expose pause/resume and activity events while keeping work off the UI thread."""

    monitoring_changed = Signal(bool)
    status_changed = Signal(object)
    activity_observed = Signal(ActivityObservation)
    observation_saved = Signal(int, ActivityObservation)
    error_occurred = Signal(str)

    def __init__(
        self,
        settings: Settings,
        parent: QObject | None = None,
        pipeline_factory: PipelineFactory = create_default_pipeline,
        summary_generator: SummaryGenerator | None = None,
        cancel_active_work: Callable[[], None] | None = None,
        privacy_settings_provider: Callable[[], PrivacySettings] | None = None,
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
        self._cancel_active_work = cancel_active_work
        self._privacy_settings_provider = privacy_settings_provider
        self._pipeline_reload_requested = threading.Event()
        self._state_lock = threading.Lock()
        self._requested = threading.Event()
        self._stop_requested = threading.Event()
        self._shutdown_requested = False
        self._wake = threading.Event()
        self._observation_count = 0
        self._active_pipeline: ActivityPipeline | None = None
        self._health = MonitoringHealth(
            state="disabled",
            enabled=False,
            observation_count=0,
        )
        self._thread = threading.Thread(
            target=self._run,
            name="PawsActivityMonitor",
            daemon=True,
        )

    @property
    def is_enabled(self) -> bool:
        return self._requested.is_set()

    def health_snapshot(self) -> MonitoringHealth:
        with self._state_lock:
            return self._health

    def _update_health(
        self,
        *,
        state: str,
        enabled: bool | None = None,
        pipeline: ActivityPipeline | None = None,
        last_db_write_ms: float | None = None,
        last_error_category: str | None = None,
    ) -> None:
        with self._state_lock:
            prev = self._health
            effective_enabled = self._requested.is_set() if enabled is None else enabled
            ocr_health = None
            last_capture_ms = prev.last_capture_ms
            last_ocr_ms = prev.last_ocr_ms
            if pipeline is not None:
                get_ocr_health = getattr(pipeline, "ocr_health", None)
                if callable(get_ocr_health):
                    ocr_health = get_ocr_health()
                last_capture_ms = float(getattr(pipeline, "last_capture_ms", last_capture_ms))
                last_ocr_ms = float(getattr(pipeline, "last_ocr_ms", last_ocr_ms))
            health = MonitoringHealth(
                state=state,
                enabled=effective_enabled,
                observation_count=self._observation_count,
                ocr_worker_state=(
                    str(getattr(ocr_health, "state", "stopped"))
                    if ocr_health is not None
                    else ("stopped" if not effective_enabled else prev.ocr_worker_state)
                ),
                ocr_worker_pid=(
                    getattr(ocr_health, "worker_pid", None)
                    if ocr_health is not None
                    else (None if not effective_enabled else prev.ocr_worker_pid)
                ),
                ocr_queue_depth=(
                    int(getattr(ocr_health, "queue_depth", 0))
                    if ocr_health is not None
                    else (0 if not effective_enabled else prev.ocr_queue_depth)
                ),
                ocr_dropped_frames=(
                    int(getattr(ocr_health, "dropped_frames", prev.ocr_dropped_frames))
                    if ocr_health is not None
                    else prev.ocr_dropped_frames
                ),
                ocr_timeout_count=(
                    int(getattr(ocr_health, "timeout_count", prev.ocr_timeout_count))
                    if ocr_health is not None
                    else prev.ocr_timeout_count
                ),
                ocr_crash_count=(
                    int(getattr(ocr_health, "crash_count", prev.ocr_crash_count))
                    if ocr_health is not None
                    else prev.ocr_crash_count
                ),
                ocr_restart_count=(
                    int(getattr(ocr_health, "restart_count", prev.ocr_restart_count))
                    if ocr_health is not None
                    else prev.ocr_restart_count
                ),
                last_capture_ms=last_capture_ms,
                last_ocr_ms=last_ocr_ms,
                last_db_write_ms=(
                    prev.last_db_write_ms if last_db_write_ms is None else last_db_write_ms
                ),
                last_error_category=(
                    prev.last_error_category if last_error_category is None else last_error_category
                ),
            )
            self._health = health
        self.status_changed.emit(health)

    def start_background(self) -> None:
        with self._state_lock:
            if self._stop_requested.is_set():
                return
            if self._thread.ident is None:
                self._thread.start()

    def _current_privacy_settings(self) -> PrivacySettings:
        if self._privacy_settings_provider is not None:
            try:
                return self._privacy_settings_provider()
            except Exception:
                logger.warning("Could not read privacy settings; using defaults.")
        return PrivacySettings(
            excluded_processes=self._settings.excluded_processes,
            excluded_domains=getattr(self._settings, "excluded_domains", ()),
        )

    def update_privacy_settings(self, _privacy_settings: PrivacySettings) -> None:
        """Apply updated privacy/detection controls without spawning duplicate sessions."""
        self._pipeline_reload_requested.set()
        self._wake.set()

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
        self._update_health(
            state="initializing" if enabled else "stopping",
            enabled=enabled,
            last_error_category="none" if enabled else None,
        )
        self.monitoring_changed.emit(enabled)

    def shutdown(self, timeout_seconds: float = 5.0) -> None:
        with self._state_lock:
            already_stopping = self._shutdown_requested
            self._shutdown_requested = True
            self._requested.clear()
            self._stop_requested.set()
            self._wake.set()
            thread_started = self._thread.ident is not None
        if self._cancel_active_work is not None:
            try:
                self._cancel_active_work()
            except Exception:
                logger.exception("Error cancelling active monitoring work during shutdown.")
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
                processing_duration_ms=(time.perf_counter() - initialization_started_at) * 1000,
            )
        except Exception as error:
            log_monitor_stage(
                logger,
                "sqlite_initialize",
                False,
                error_category=type(error).__name__,
                processing_duration_ms=(time.perf_counter() - initialization_started_at) * 1000,
            )
            self.error_occurred.emit(
                f"Activity memory initialization failed: {type(error).__name__}."
            )
            next_maintenance_at = time.monotonic() + 60.0

        if self._stop_requested.is_set():
            log_monitor_stage(logger, "worker_shutdown", True, observation_count=0)
            return

        if store_ready:
            retention_started_at = time.perf_counter()
            try:
                now = datetime.now().astimezone()
                self._retention.recover_unfinished_jobs(now)
                self._retention.run(now, stop_requested=self._stop_requested.is_set)
                log_monitor_stage(
                    logger,
                    "retention_recovery",
                    True,
                    processing_duration_ms=(time.perf_counter() - retention_started_at) * 1000,
                )
                next_maintenance_at = time.monotonic() + self._retention.seconds_until_next_run(
                    datetime.now().astimezone()
                )
            except Exception as error:
                log_monitor_stage(
                    logger,
                    "retention_recovery",
                    False,
                    error_category=type(error).__name__,
                    processing_duration_ms=(time.perf_counter() - retention_started_at) * 1000,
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
                    "sqlite_reinitialize" if not store_ready else "retention_maintenance"
                )
                maintenance_started_at = time.perf_counter()
                try:
                    if not store_ready:
                        self._store.initialize()
                        log_monitor_stage(
                            logger,
                            "sqlite_reinitialize",
                            True,
                            processing_duration_ms=(time.perf_counter() - maintenance_started_at)
                            * 1000,
                        )
                        maintenance_stage = "retention_recovery"
                        maintenance_started_at = time.perf_counter()
                        self._retention.recover_unfinished_jobs(datetime.now().astimezone())
                        log_monitor_stage(
                            logger,
                            "retention_recovery",
                            True,
                            processing_duration_ms=(time.perf_counter() - maintenance_started_at)
                            * 1000,
                        )
                        store_ready = True
                    now = datetime.now().astimezone()
                    maintenance_stage = "retention_maintenance"
                    maintenance_started_at = time.perf_counter()
                    self._retention.run(now, stop_requested=self._stop_requested.is_set)
                    log_monitor_stage(
                        logger,
                        "retention_maintenance",
                        True,
                        processing_duration_ms=(time.perf_counter() - maintenance_started_at)
                        * 1000,
                    )
                    next_maintenance_at = time.monotonic() + self._retention.seconds_until_next_run(
                        datetime.now().astimezone()
                    )
                except Exception as error:
                    log_monitor_stage(
                        logger,
                        maintenance_stage,
                        False,
                        error_category=type(error).__name__,
                        processing_duration_ms=(time.perf_counter() - maintenance_started_at)
                        * 1000,
                    )
                    self.error_occurred.emit(f"Activity retention failed: {type(error).__name__}.")
                    next_maintenance_at = monotonic_now + 3600.0

            if not self._requested.is_set() or not store_ready:
                if pipeline is not None:
                    pipeline.close()
                    pipeline = None
                    self._active_pipeline = None
                    self._update_health(state="disabled", enabled=False)
                if self._stop_requested.is_set():
                    break
                wait_seconds = max(0.1, next_maintenance_at - time.monotonic())
                self._wake.wait(wait_seconds)
                continue

            stage = "pipeline_initialization"
            stage_started_at = time.perf_counter()
            try:
                if self._pipeline_reload_requested.is_set() and pipeline is not None:
                    self._pipeline_reload_requested.clear()
                    pipeline.close()
                    pipeline = None
                    self._active_pipeline = None
                if pipeline is None:
                    if self._pipeline_factory is create_default_pipeline:
                        pipeline = create_default_pipeline(
                            self._settings,
                            privacy_settings=self._current_privacy_settings(),
                        )
                    else:
                        pipeline = self._pipeline_factory(self._settings)
                    self._active_pipeline = pipeline
                    starter = getattr(pipeline, "start", None)
                    if callable(starter):
                        starter()
                    log_monitor_stage(
                        logger,
                        "pipeline_initialize",
                        True,
                        observation_count=self._observation_count,
                        processing_duration_ms=(time.perf_counter() - stage_started_at) * 1000,
                    )
                    self._update_health(
                        state="running",
                        enabled=True,
                        pipeline=pipeline,
                        last_error_category="none",
                    )
                stage = "pipeline_poll"
                stage_started_at = time.perf_counter()
                result = pipeline.poll(
                    cancelled=lambda: self._stop_requested.is_set() or not self._requested.is_set()
                )
                if (
                    result.observation is not None
                    and self._requested.is_set()
                    and not self._stop_requested.is_set()
                ):
                    stage = "sqlite_persistence"
                    stage_started_at = time.perf_counter()
                    observation_id = self._store.add_observation(result.observation)
                    db_write_ms = (time.perf_counter() - stage_started_at) * 1000.0
                    self._observation_count += 1
                    log_monitor_stage(
                        logger,
                        "sqlite_persistence",
                        True,
                        observation_count=self._observation_count,
                        processing_duration_ms=db_write_ms,
                    )
                    self._update_health(
                        state=self._derive_state(pipeline),
                        enabled=True,
                        pipeline=pipeline,
                        last_db_write_ms=db_write_ms,
                        last_error_category="none",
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
                        processing_duration_ms=(time.perf_counter() - stage_started_at) * 1000,
                    )
                elif self._requested.is_set() and not self._stop_requested.is_set():
                    self._update_health(
                        state=self._derive_state(pipeline),
                        enabled=True,
                        pipeline=pipeline,
                    )
                if self._stop_requested.is_set():
                    break
                maintenance_wait = max(
                    0.1,
                    next_maintenance_at - time.monotonic(),
                )
                self._wake.wait(min(result.next_interval_seconds, maintenance_wait))
            except Exception as error:
                log_monitor_stage(
                    logger,
                    stage,
                    False,
                    error_category=type(error).__name__,
                    observation_count=self._observation_count,
                    processing_duration_ms=(time.perf_counter() - stage_started_at) * 1000,
                )
                self._requested.clear()
                self._update_health(
                    state="error",
                    enabled=False,
                    pipeline=pipeline,
                    last_error_category=type(error).__name__,
                )
                self.monitoring_changed.emit(False)
                self.error_occurred.emit(f"Monitoring paused: {type(error).__name__}.")
                if self._stop_requested.is_set():
                    break
                self._wake.wait(1.0)
            finally:
                if not self._requested.is_set() and pipeline is not None:
                    pipeline.close()
                    pipeline = None
                    self._active_pipeline = None
                    if self._health.state != "error":
                        self._update_health(state="disabled", enabled=False)

        if pipeline is not None:
            pipeline.close()
            self._active_pipeline = None
        if self._health.state not in {"disabled", "error"}:
            self._update_health(state="disabled", enabled=False)

    @staticmethod
    def _derive_state(pipeline: ActivityPipeline) -> str:
        get_ocr_health = getattr(pipeline, "ocr_health", None)
        ocr_health = get_ocr_health() if callable(get_ocr_health) else None
        ocr_state = getattr(ocr_health, "state", None)
        if ocr_state == "degraded":
            return "degraded"
        if ocr_state == "error":
            return "error"
        return "running"
