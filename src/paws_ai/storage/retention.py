import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from time import perf_counter

from paws_ai.core.diagnostics import log_monitor_stage
from paws_ai.intelligence.summaries.builder import build_daily_summary
from paws_ai.monitoring.models import ActivityObservation
from paws_ai.storage.database import ActivityStore, DailySummary

logger = logging.getLogger(__name__)

DETAIL_RETENTION = timedelta(hours=24)
SUMMARY_RETENTION = timedelta(days=40)

SummaryGenerator = Callable[
    [date, Sequence[ActivityObservation], datetime],
    DailySummary,
]


class SummaryGenerationError(RuntimeError):
    pass


@dataclass(frozen=True)
class MaintenanceReport:
    summaries_created: int
    observations_deleted: int
    summaries_deleted: int
    memories_deleted: int = 0


class RetentionManager:
    def __init__(
        self,
        store: ActivityStore,
        summary_generator: SummaryGenerator = build_daily_summary,
        detail_retention: timedelta = DETAIL_RETENTION,
        summary_retention: timedelta = SUMMARY_RETENTION,
    ) -> None:
        if detail_retention <= timedelta(0):
            raise ValueError("Detailed observation retention must be positive.")
        if summary_retention <= timedelta(0):
            raise ValueError("Daily summary retention must be positive.")
        self._store = store
        self._summary_generator = summary_generator
        self._detail_retention = detail_retention
        self._summary_retention = summary_retention

    def recover_unfinished_jobs(self, now: datetime) -> None:
        current_local = now.astimezone()
        self._store.recover_unfinished_jobs(current_local.date(), now)

    def seconds_until_next_run(self, now: datetime) -> float:
        current_local = now.astimezone()
        next_midnight = datetime.combine(
            current_local.date() + timedelta(days=1),
            time.min,
            tzinfo=current_local.tzinfo,
        )
        candidates = [
            now + timedelta(hours=1),
            next_midnight,
        ]
        database_deadline = self._store.next_maintenance_deadline(
            now,
            self._detail_retention,
        )
        if database_deadline is not None:
            candidates.append(database_deadline)
        return max(0.1, (min(candidates) - now).total_seconds())

    def run(
        self,
        now: datetime,
        *,
        stop_requested: Callable[[], bool] | None = None,
    ) -> MaintenanceReport:
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("Retention timestamps must be timezone-aware.")

        current_local = now.astimezone()
        self._store.enqueue_completed_days(current_local.date(), now)
        summaries_created = 0
        failures: list[date] = []

        for summary_date in self._store.pending_summary_dates(now):
            if stop_requested is not None and stop_requested():
                break
            if self._store.has_daily_summary(summary_date):
                self._store.mark_summary_completed(summary_date, now)
                continue

            self._store.mark_summary_running(summary_date, now)
            observations = self._store.observations_for_date(summary_date)
            generation_started_at = perf_counter()
            try:
                summary = self._summary_generator(summary_date, observations, now)
                if summary.summary_date != summary_date:
                    raise ValueError("Summary generator returned the wrong calendar day.")
                summary = replace(
                    summary,
                    summary_retention=self._summary_retention,
                )
                self._store.commit_daily_summary(summary)
            except Exception as error:
                self._store.mark_summary_failed(
                    summary_date,
                    type(error).__name__,
                    now,
                    now + timedelta(hours=1),
                )
                log_monitor_stage(
                    logger,
                    "daily_summary_generation",
                    False,
                    error_category=type(error).__name__,
                    observation_count=len(observations),
                    processing_duration_ms=(
                        perf_counter() - generation_started_at
                    )
                    * 1000,
                )
                failures.append(summary_date)
                continue
            summaries_created += 1

        if stop_requested is not None and stop_requested():
            return MaintenanceReport(
                summaries_created=summaries_created,
                observations_deleted=0,
                summaries_deleted=0,
                memories_deleted=0,
            )

        detail_rows_deleted = self._store.delete_expired_observations(
            now - self._detail_retention
        )
        summary_rows_deleted = self._store.delete_expired_summaries(now)
        memory_rows_deleted = self._store.delete_expired_memories(now)
        self._store.delete_expired_jobs(now - self._summary_retention)
        if failures:
            failed_dates = ", ".join(day.isoformat() for day in failures)
            raise SummaryGenerationError(
                f"Daily summary generation failed for {failed_dates}; "
                "unsummarized detailed observations were retained."
            )
        return MaintenanceReport(
            summaries_created=summaries_created,
            observations_deleted=detail_rows_deleted,
            summaries_deleted=summary_rows_deleted,
            memories_deleted=memory_rows_deleted,
        )
