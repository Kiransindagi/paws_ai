import logging
import time
from collections.abc import Callable
from datetime import datetime, timezone
from typing import TypeVar

_T = TypeVar("_T")


def log_monitor_stage(
    logger: logging.Logger,
    stage: str,
    success: bool,
    *,
    error_category: str = "none",
    observation_count: int = 0,
    processing_duration_ms: float = 0.0,
) -> None:
    timestamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    logger.log(
        logging.INFO if success else logging.WARNING,
        "monitor stage=%s timestamp=%s success=%s error_category=%s "
        "observation_count=%d processing_duration_ms=%.1f",
        stage,
        timestamp,
        str(success).lower(),
        error_category,
        observation_count,
        processing_duration_ms,
    )


def run_monitor_stage(
    logger: logging.Logger,
    stage: str,
    operation: Callable[[], _T],
    *,
    succeeds: Callable[[_T], bool] | None = None,
    failure_category: str = "stage_failed",
) -> _T:
    started_at = time.perf_counter()
    try:
        result = operation()
    except Exception as error:
        log_monitor_stage(
            logger,
            stage,
            False,
            error_category=type(error).__name__,
            processing_duration_ms=(time.perf_counter() - started_at) * 1000,
        )
        raise

    success = succeeds(result) if succeeds is not None else True
    log_monitor_stage(
        logger,
        stage,
        success,
        error_category="none" if success else failure_category,
        processing_duration_ms=(time.perf_counter() - started_at) * 1000,
    )
    return result
