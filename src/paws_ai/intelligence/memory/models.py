"""Typed contracts and error types for PAWS AI semantic memory."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal

MemoryType = Literal[
    "daily_summary",
    "work_session",
    "focus_pattern",
    "distraction_pattern",
    "goal_context",
    "recommendation_outcome",
]

RetrievalMode = Literal["hybrid_vector", "keyword_fallback"]

VALID_MEMORY_TYPES: frozenset[str] = frozenset(
    {
        "daily_summary",
        "work_session",
        "focus_pattern",
        "distraction_pattern",
        "goal_context",
        "recommendation_outcome",
    }
)


class DimensionMismatchError(ValueError):
    """Raised when an embedding vector dimension conflicts with stored metadata."""


@dataclass(frozen=True)
class MemoryCandidate:
    """Privacy-safe derived summary awaiting deduplication, embedding, and storage."""

    memory_type: MemoryType
    memory_date: date
    abstract: str
    keywords: tuple[str, ...] = ()
    metadata: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class MemoryRecord:
    """Persisted derived memory entry and optional compact embedding vector."""

    memory_id: str
    memory_type: MemoryType
    memory_date: date
    content_hash: str
    abstract: str
    keywords: tuple[str, ...]
    metadata: dict[str, object]
    embedding: tuple[float, ...] | None
    embedding_dimension: int
    embedding_model: str
    provider_id: str
    created_at: datetime
    updated_at: datetime
    expires_at: datetime


@dataclass(frozen=True)
class RetrievedMemory:
    """Ranked historical memory returned by hybrid or keyword-fallback retrieval."""

    record: MemoryRecord
    score: float
    similarity_score: float
    keyword_score: float
    recency_score: float
    type_weight: float
    retrieval_mode: RetrievalMode
    origin_summary: str


@dataclass(frozen=True)
class MemoryStatus:
    """Live diagnostic snapshot of the opt-in semantic memory subsystem."""

    enabled: bool
    provider_id: str
    embedding_model: str
    embeddings_available: bool
    total_memories: int
    embedded_memories: int
    storage_bytes: int
    last_generation_ms: float | None = None
    last_retrieval_ms: float | None = None
    last_error: str = ""


@dataclass(frozen=True)
class IngestReport:
    """Outcome report for one daily summary memory ingestion pass."""

    candidates_considered: int
    stored: int
    skipped_duplicate: int
    skipped_sensitive: int
    embedded: int
    fallback_without_embedding: int
    latency_ms: float
    error: str = ""
