"""Opt-in, privacy-conscious semantic memory and contextual retrieval subsystem."""

from paws_ai.intelligence.memory.deduplication import (
    compute_content_hash,
    deduplicate_candidates,
    extract_keywords,
    is_sensitive_text,
    normalize_abstract,
)
from paws_ai.intelligence.memory.embeddings import (
    DEFAULT_EMBEDDING_MODELS,
    EmbeddingClient,
    EmbeddingOutcome,
    pack_embedding,
    resolve_embedding_target,
    unpack_embedding,
)
from paws_ai.intelligence.memory.models import (
    VALID_MEMORY_TYPES,
    DimensionMismatchError,
    IngestReport,
    MemoryCandidate,
    MemoryRecord,
    MemoryStatus,
    MemoryType,
    RetrievalMode,
    RetrievedMemory,
)
from paws_ai.intelligence.memory.repository import MemoryRepository
from paws_ai.intelligence.memory.retention import MemoryRetentionManager
from paws_ai.intelligence.memory.retrieval import MemoryRetriever
from paws_ai.intelligence.memory.service import SemanticMemoryService
from paws_ai.intelligence.memory.summarization import build_memories_from_daily_summary

__all__ = [
    "DEFAULT_EMBEDDING_MODELS",
    "VALID_MEMORY_TYPES",
    "DimensionMismatchError",
    "EmbeddingClient",
    "EmbeddingOutcome",
    "IngestReport",
    "MemoryCandidate",
    "MemoryRecord",
    "MemoryRepository",
    "MemoryRetentionManager",
    "MemoryRetriever",
    "MemoryStatus",
    "MemoryType",
    "RetrievalMode",
    "RetrievedMemory",
    "SemanticMemoryService",
    "build_memories_from_daily_summary",
    "compute_content_hash",
    "deduplicate_candidates",
    "extract_keywords",
    "is_sensitive_text",
    "normalize_abstract",
    "pack_embedding",
    "resolve_embedding_target",
    "unpack_embedding",
]
