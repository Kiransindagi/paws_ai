"""Hybrid semantic + keyword + recency + type-aware retrieval with duplicate suppression."""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from datetime import date, timedelta

import numpy as np

from paws_ai.intelligence.memory.deduplication import extract_keywords
from paws_ai.intelligence.memory.embeddings import EmbeddingClient
from paws_ai.intelligence.memory.models import MemoryRecord, RetrievalMode, RetrievedMemory
from paws_ai.intelligence.memory.repository import MemoryRepository
from paws_ai.intelligence.settings import LocalAISettings

_TYPE_WEIGHTS: dict[str, float] = {
    "daily_summary": 1.0,
    "focus_pattern": 0.95,
    "distraction_pattern": 0.92,
    "work_session": 0.90,
    "recommendation_outcome": 0.85,
    "goal_context": 0.82,
}


def _jaccard(left: set[str], right: set[str]) -> float:
    if not left or not right:
        return 0.0
    union = left | right
    return len(left & right) / len(union) if union else 0.0


def _cosine_similarity_batch(query_vec: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    """Compute exact cosine similarity between ``query_vec`` (D,) and ``matrix`` (N, D)."""
    query_norm = float(np.linalg.norm(query_vec))
    if query_norm <= 0.0 or not math.isfinite(query_norm):
        return np.zeros(matrix.shape[0], dtype=np.float32)
    row_norms = np.linalg.norm(matrix, axis=1)
    safe_norms = np.where(row_norms > 0.0, row_norms, 1.0)
    dots = matrix @ query_vec
    sims = dots / (safe_norms * query_norm)
    sims = np.where(row_norms > 0.0, sims, 0.0)
    return np.clip(sims, -1.0, 1.0)


def _cosine_pair(left: Sequence[float], right: Sequence[float]) -> float:
    if len(left) != len(right) or not left:
        return 0.0
    a = np.asarray(left, dtype=np.float32)
    b = np.asarray(right, dtype=np.float32)
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom <= 0.0 or not math.isfinite(denom):
        return 0.0
    return float(np.clip(np.dot(a, b) / denom, -1.0, 1.0))


class MemoryRetriever:
    """Ranks relevant historical memories using vector cosine, keywords, recency, and type."""

    def __init__(
        self,
        repository: MemoryRepository,
        embedding_client: EmbeddingClient | None = None,
    ) -> None:
        self._repository = repository
        self._embedding_client = embedding_client

    def retrieve(
        self,
        query_text: str,
        *,
        preferences: LocalAISettings,
        reference_date: date | None = None,
        query_categories: Iterable[str] = (),
        memory_types: Sequence[str] | None = None,
        limit: int = 5,
        max_age_days: int = 40,
        min_score: float = 0.15,
        candidate_limit: int = 1200,
    ) -> list[RetrievedMemory]:
        """Return up to ``limit`` relevant, deduplicated historical memories."""
        if not preferences.semantic_memory_enabled or not query_text.strip() or limit <= 0:
            return []

        ref_date = reference_date or date.today()
        since_date = ref_date - timedelta(days=max(1, int(max_age_days)))
        candidates = self._repository.list_memories(
            memory_types=memory_types,
            since_date=since_date,
            until_date=ref_date,
            limit=max(1, int(candidate_limit)),
        )
        if not candidates:
            return []

        query_keywords = set(extract_keywords(query_text, query_categories))
        query_vec: np.ndarray | None = None
        query_provider = ""
        query_model = ""
        query_dim = 0

        if self._embedding_client is not None:
            outcome = self._embedding_client.embed_texts([query_text], preferences)
            if outcome.available and outcome.vectors and outcome.dimensions > 0:
                query_vec = np.asarray(outcome.vectors[0], dtype=np.float32)
                query_provider = outcome.provider_id
                query_model = outcome.model
                query_dim = outcome.dimensions

        vector_scores: dict[int, float] = {}
        if query_vec is not None:
            matching_indices: list[int] = []
            matching_rows: list[np.ndarray] = []
            for idx, record in enumerate(candidates):
                if (
                    record.embedding is not None
                    and record.embedding_dimension == query_dim
                    and record.provider_id == query_provider
                    and record.embedding_model == query_model
                ):
                    matching_indices.append(idx)
                    matching_rows.append(np.asarray(record.embedding, dtype=np.float32))
            if matching_rows:
                matrix = np.vstack(matching_rows)
                sims = _cosine_similarity_batch(query_vec, matrix)
                for row_pos, cand_idx in enumerate(matching_indices):
                    vector_scores[cand_idx] = max(0.0, float(sims[row_pos]))

        ranked: list[RetrievedMemory] = []
        for idx, record in enumerate(candidates):
            rec_keywords = set(record.keywords) | set(extract_keywords(record.abstract))
            kw_score = _jaccard(query_keywords, rec_keywords)
            age_days = max(0, (ref_date - record.memory_date).days)
            recency_score = math.exp(-age_days / 21.0)
            type_weight = _TYPE_WEIGHTS.get(record.memory_type, 0.8)

            if idx in vector_scores:
                sim_score = vector_scores[idx]
                # Require genuine semantic or lexical relevance — never rank on recency alone.
                if max(sim_score, kw_score) < 0.12:
                    continue
                total = (
                    0.55 * sim_score
                    + 0.20 * kw_score
                    + 0.15 * recency_score
                    + 0.10 * type_weight
                )
                mode: RetrievalMode = "hybrid_vector"
            else:
                sim_score = 0.0
                if kw_score <= 0.0:
                    continue
                total = 0.65 * kw_score + 0.25 * recency_score + 0.10 * type_weight
                mode = "keyword_fallback"

            if total < min_score:
                continue

            origin = _build_origin_summary(record, mode, sim_score, kw_score)
            ranked.append(
                RetrievedMemory(
                    record=record,
                    score=round(total, 4),
                    similarity_score=round(sim_score, 4),
                    keyword_score=round(kw_score, 4),
                    recency_score=round(recency_score, 4),
                    type_weight=round(type_weight, 4),
                    retrieval_mode=mode,
                    origin_summary=origin,
                )
            )

        ranked.sort(key=lambda item: (-item.score, item.record.memory_date), reverse=False)
        selected: list[RetrievedMemory] = []
        selected_hashes: set[str] = set()
        selected_tokens: list[set[str]] = []

        for item in ranked:
            if item.record.content_hash in selected_hashes:
                continue
            cand_tokens = set(extract_keywords(item.record.abstract))
            is_dup = any(_jaccard(cand_tokens, prev) >= 0.85 for prev in selected_tokens)
            if not is_dup and item.record.embedding is not None:
                is_dup = any(
                    prev.record.embedding is not None
                    and prev.record.provider_id == item.record.provider_id
                    and prev.record.embedding_model == item.record.embedding_model
                    and prev.record.embedding_dimension == item.record.embedding_dimension
                    and _cosine_pair(item.record.embedding, prev.record.embedding) >= 0.96
                    for prev in selected
                )
            if is_dup:
                continue
            selected.append(item)
            selected_hashes.add(item.record.content_hash)
            selected_tokens.append(cand_tokens)
            if len(selected) >= limit:
                break

        return selected


def _build_origin_summary(
    record: MemoryRecord,
    mode: RetrievalMode,
    sim_score: float,
    kw_score: float,
) -> str:
    label = record.memory_type.replace("_", " ")
    if mode == "hybrid_vector":
        return (
            f"{label} from {record.memory_date.isoformat()} "
            f"(vector={sim_score:.2f}, kw={kw_score:.2f}, "
            f"{record.provider_id}/{record.embedding_model})"
        )
    return (
        f"{label} from {record.memory_date.isoformat()} "
        f"(keyword fallback, kw={kw_score:.2f})"
    )
