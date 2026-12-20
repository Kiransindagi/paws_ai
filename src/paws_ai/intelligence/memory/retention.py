"""Retention and orphan cleanup helpers for semantic memory embeddings."""

from __future__ import annotations

from datetime import date, datetime

from paws_ai.intelligence.memory.repository import MemoryRepository
from paws_ai.storage.database import ActivityStore

_SUMMARY_DERIVED_TYPES = (
    "daily_summary",
    "work_session",
    "focus_pattern",
    "distraction_pattern",
    "recommendation_outcome",
)


class MemoryRetentionManager:
    """Keeps ``memory_embeddings`` aligned with source summaries and retention windows."""

    def __init__(self, repository: MemoryRepository, store: ActivityStore) -> None:
        self._repository = repository
        self._store = store

    def purge_expired(self, now: datetime) -> int:
        """Delete memories whose expiration timestamp is at or before ``now``."""
        return self._repository.delete_expired(now)

    def purge_orphaned_summary_memories(self) -> int:
        """Remove summary-derived memories whose source day no longer exists."""
        placeholders = ",".join("?" for _ in _SUMMARY_DERIVED_TYPES)
        with self._store._connect() as connection:
            cursor = connection.execute(
                f"""
                DELETE FROM memory_embeddings
                WHERE memory_type IN ({placeholders})
                  AND NOT EXISTS (
                      SELECT 1 FROM daily_summaries
                      WHERE daily_summaries.summary_date = memory_embeddings.memory_date
                  )
                  AND NOT EXISTS (
                      SELECT 1 FROM activity_observations
                      WHERE activity_observations.local_date = memory_embeddings.memory_date
                  )
                """,
                list(_SUMMARY_DERIVED_TYPES),
            )
            return cursor.rowcount

    def delete_for_date(self, target_date: date) -> int:
        """Delete every semantic memory associated with one local date."""
        return self._repository.delete_by_date(target_date)

    def delete_all(self) -> int:
        """Delete every semantic memory record."""
        return self._repository.delete_all()
