"""High-level opt-in semantic memory service with non-blocking background ingestion."""

from __future__ import annotations

import logging
import queue
import threading
import time
import uuid
from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, date, datetime, timedelta

from paws_ai.intelligence.analytics.engine import DailyAnalytics
from paws_ai.intelligence.memory.deduplication import (
    compute_content_hash,
    deduplicate_candidates,
)
from paws_ai.intelligence.memory.embeddings import EmbeddingClient, resolve_embedding_target
from paws_ai.intelligence.memory.models import (
    DimensionMismatchError,
    IngestReport,
    MemoryCandidate,
    MemoryRecord,
    MemoryStatus,
    RetrievedMemory,
)
from paws_ai.intelligence.memory.repository import MemoryRepository
from paws_ai.intelligence.memory.retention import MemoryRetentionManager
from paws_ai.intelligence.memory.retrieval import MemoryRetriever
from paws_ai.intelligence.memory.summarization import build_memories_from_daily_summary
from paws_ai.intelligence.providers.manager import AIProviderManager
from paws_ai.intelligence.settings import LocalAISettings
from paws_ai.storage.database import ActivityStore, DailySummary

logger = logging.getLogger(__name__)

_MAX_QUEUE_SIZE = 16


class SemanticMemoryService:
    """Coordinates opt-in memory generation, embedding, storage, retrieval, and cleanup."""

    def __init__(
        self,
        store: ActivityStore,
        get_preferences: Callable[[], LocalAISettings],
        *,
        provider_manager: AIProviderManager | None = None,
        sensitive_terms: Iterable[str] = (),
        excluded_processes: Iterable[str] = (),
    ) -> None:
        self._store = store
        self._get_preferences = get_preferences
        self._sensitive_terms = tuple(sensitive_terms)
        self._excluded_processes = tuple(excluded_processes)
        self.repository = MemoryRepository(store)
        self.embedding_client = EmbeddingClient(provider_manager)
        self.retriever = MemoryRetriever(self.repository, self.embedding_client)
        self.retention = MemoryRetentionManager(self.repository, store)

        self._lock = threading.Lock()
        self._last_generation_ms: float | None = None
        self._last_retrieval_ms: float | None = None
        self._last_error = ""
        self._embeddings_available = False

        self._queue: queue.Queue[tuple[DailySummary, DailyAnalytics | None, tuple[str, ...]]] = (
            queue.Queue(maxsize=_MAX_QUEUE_SIZE)
        )
        self._stop_event = threading.Event()
        self._worker: threading.Thread | None = None

    def is_enabled(self) -> bool:
        return bool(self._get_preferences().semantic_memory_enabled)

    def submit_daily_summary(
        self,
        summary: DailySummary,
        *,
        analytics: DailyAnalytics | None = None,
        goals: Sequence[str] = (),
    ) -> bool:
        """Enqueue derived memory generation without blocking monitoring or GUI threads."""
        if not self.is_enabled():
            return False
        self._ensure_worker_started()
        try:
            self._queue.put_nowait((summary, analytics, tuple(goals)))
            return True
        except queue.Full:
            logger.debug("memory stage=enqueue dropped=queue_full")
            return False

    def ingest_daily_summary(
        self,
        summary: DailySummary,
        *,
        analytics: DailyAnalytics | None = None,
        goals: Sequence[str] = (),
        now: datetime | None = None,
    ) -> IngestReport:
        """Generate, filter, deduplicate, optionally embed, and atomically store memories."""
        started = time.perf_counter()
        preferences = self._get_preferences()
        if not preferences.semantic_memory_enabled:
            return IngestReport(
                candidates_considered=0,
                stored=0,
                skipped_duplicate=0,
                skipped_sensitive=0,
                embedded=0,
                fallback_without_embedding=0,
                latency_ms=0.0,
            )

        candidates, skipped_sensitive = build_memories_from_daily_summary(
            summary,
            analytics,
            goals=goals,
            sensitive_terms=self._sensitive_terms,
            excluded_processes=self._excluded_processes,
        )
        unique_candidates = deduplicate_candidates(candidates)
        batch_dups = len(candidates) - len(unique_candidates)
        if not unique_candidates:
            elapsed = (time.perf_counter() - started) * 1000.0
            with self._lock:
                self._last_generation_ms = elapsed
            return IngestReport(
                candidates_considered=len(candidates),
                stored=0,
                skipped_duplicate=batch_dups,
                skipped_sensitive=skipped_sensitive,
                embedded=0,
                fallback_without_embedding=0,
                latency_ms=elapsed,
            )

        hashed: list[tuple[MemoryCandidate, str]] = [
            (cand, compute_content_hash(cand.memory_type, cand.memory_date, cand.abstract))
            for cand in unique_candidates
        ]
        existing = self.repository.existing_hashes([digest for _cand, digest in hashed])
        fresh = [(cand, digest) for cand, digest in hashed if digest not in existing]
        skipped_duplicate = batch_dups + (len(hashed) - len(fresh))

        if not fresh:
            elapsed = (time.perf_counter() - started) * 1000.0
            with self._lock:
                self._last_generation_ms = elapsed
            return IngestReport(
                candidates_considered=len(candidates),
                stored=0,
                skipped_duplicate=skipped_duplicate,
                skipped_sensitive=skipped_sensitive,
                embedded=0,
                fallback_without_embedding=0,
                latency_ms=elapsed,
            )

        timestamp = (now or datetime.now(UTC)).astimezone(UTC)
        retention_days = float(preferences.memory_retention_days)
        expires_at = timestamp + timedelta(days=retention_days)

        outcome = self.embedding_client.embed_texts(
            [cand.abstract for cand, _digest in fresh],
            preferences,
        )
        embedded_count = 0
        fallback_count = 0
        records: list[MemoryRecord] = []

        for idx, (cand, digest) in enumerate(fresh):
            vec: tuple[float, ...] | None = None
            dim = 0
            model_name = outcome.model
            provider_id = outcome.provider_id
            if outcome.available and outcome.vectors is not None:
                vec = outcome.vectors[idx]
                dim = outcome.dimensions
                embedded_count += 1
            else:
                fallback_count += 1
                model_name = ""
                provider_id = ""
            records.append(
                MemoryRecord(
                    memory_id=uuid.uuid4().hex,
                    memory_type=cand.memory_type,
                    memory_date=cand.memory_date,
                    content_hash=digest,
                    abstract=cand.abstract,
                    keywords=cand.keywords,
                    metadata=cand.metadata,
                    embedding=vec,
                    embedding_dimension=dim,
                    embedding_model=model_name,
                    provider_id=provider_id,
                    created_at=timestamp,
                    updated_at=timestamp,
                    expires_at=expires_at,
                )
            )

        error_text = "" if outcome.available else outcome.error
        try:
            inserted, db_skipped = self.repository.save_batch(records)
            skipped_duplicate += db_skipped
        except DimensionMismatchError as error:
            # Retry storing text abstracts without conflicting vectors so derived context survives.
            error_text = str(error)
            fallback_records = [
                MemoryRecord(
                    memory_id=rec.memory_id,
                    memory_type=rec.memory_type,
                    memory_date=rec.memory_date,
                    content_hash=rec.content_hash,
                    abstract=rec.abstract,
                    keywords=rec.keywords,
                    metadata=rec.metadata,
                    embedding=None,
                    embedding_dimension=0,
                    embedding_model="",
                    provider_id="",
                    created_at=rec.created_at,
                    updated_at=rec.updated_at,
                    expires_at=rec.expires_at,
                )
                for rec in records
            ]
            inserted, db_skipped = self.repository.save_batch(fallback_records)
            skipped_duplicate += db_skipped
            embedded_count = 0
            fallback_count = len(fallback_records)

        elapsed = (time.perf_counter() - started) * 1000.0
        with self._lock:
            self._last_generation_ms = elapsed
            self._embeddings_available = outcome.available and not error_text
            self._last_error = error_text

        logger.debug(
            "memory stage=ingest stored=%d dup=%d sensitive=%d embedded=%d "
            "fallback=%d latency_ms=%.1f",
            inserted,
            skipped_duplicate,
            skipped_sensitive,
            embedded_count,
            fallback_count,
            elapsed,
        )
        return IngestReport(
            candidates_considered=len(candidates),
            stored=inserted,
            skipped_duplicate=skipped_duplicate,
            skipped_sensitive=skipped_sensitive,
            embedded=embedded_count,
            fallback_without_embedding=fallback_count,
            latency_ms=elapsed,
            error=error_text,
        )

    def retrieve(
        self,
        query_text: str,
        *,
        reference_date: date | None = None,
        query_categories: Iterable[str] = (),
        memory_types: Sequence[str] | None = None,
        limit: int = 5,
    ) -> list[RetrievedMemory]:
        """Retrieve relevant historical memories if semantic memory is enabled."""
        preferences = self._get_preferences()
        if not preferences.semantic_memory_enabled:
            return []
        started = time.perf_counter()
        results = self.retriever.retrieve(
            query_text,
            preferences=preferences,
            reference_date=reference_date,
            query_categories=query_categories,
            memory_types=memory_types,
            limit=limit,
            max_age_days=max(1, int(preferences.memory_retention_days)),
        )
        elapsed = (time.perf_counter() - started) * 1000.0
        with self._lock:
            self._last_retrieval_ms = elapsed
            if any(item.retrieval_mode == "hybrid_vector" for item in results):
                self._embeddings_available = True
        return results

    def list_memories(self, *, limit: int = 100) -> list[MemoryRecord]:
        return self.repository.list_memories(limit=limit)

    def delete_memory(self, memory_id: str) -> bool:
        return self.repository.delete_by_id(memory_id)

    def clear_all_memories(self) -> int:
        return self.retention.delete_all()

    def run_retention(self, now: datetime | None = None) -> tuple[int, int]:
        """Delete expired memories and any orphaned summary-derived vectors."""
        timestamp = (now or datetime.now(UTC)).astimezone(UTC)
        expired = self.retention.purge_expired(timestamp)
        orphans = self.retention.purge_orphaned_summary_memories()
        return expired, orphans

    def status(self) -> MemoryStatus:
        preferences = self._get_preferences()
        provider_id, model_name = resolve_embedding_target(preferences)
        total, embedded = self.repository.count_memories()
        storage_bytes = self.repository.estimated_storage_bytes()
        with self._lock:
            return MemoryStatus(
                enabled=bool(preferences.semantic_memory_enabled),
                provider_id=provider_id,
                embedding_model=model_name,
                embeddings_available=self._embeddings_available or embedded > 0,
                total_memories=total,
                embedded_memories=embedded,
                storage_bytes=storage_bytes,
                last_generation_ms=self._last_generation_ms,
                last_retrieval_ms=self._last_retrieval_ms,
                last_error=self._last_error,
            )

    @staticmethod
    def format_context_for_prompt(
        memories: Sequence[RetrievedMemory],
    ) -> list[dict[str, str]]:
        """Format retrieved memories into compact, privacy-safe prompt entries."""
        return [
            {
                "date": item.record.memory_date.isoformat(),
                "type": item.record.memory_type,
                "abstract": item.record.abstract,
                "origin": item.retrieval_mode,
            }
            for item in memories
        ]

    def shutdown(self, timeout_seconds: float = 2.0) -> None:
        self._stop_event.set()
        worker = self._worker
        if worker is not None and worker.is_alive():
            worker.join(timeout=timeout_seconds)
        self._worker = None

    def _ensure_worker_started(self) -> None:
        with self._lock:
            if self._worker is not None and self._worker.is_alive():
                return
            self._stop_event.clear()
            self._worker = threading.Thread(
                target=self._run_worker,
                name="PawsSemanticMemory",
                daemon=True,
            )
            self._worker.start()

    def _run_worker(self) -> None:
        while not self._stop_event.is_set():
            try:
                summary, analytics, goals = self._queue.get(timeout=0.25)
            except queue.Empty:
                continue
            try:
                if self.is_enabled():
                    self.ingest_daily_summary(summary, analytics=analytics, goals=goals)
            except Exception as error:
                logger.warning("Semantic memory ingestion failed: %s", type(error).__name__)
                with self._lock:
                    self._last_error = str(error)
            finally:
                self._queue.task_done()
