"""Provider-agnostic embedding client and compact float32 BLOB serialization."""

from __future__ import annotations

import logging
import math
import time
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from paws_ai.intelligence.providers.base import (
    AIProviderError,
    EmbeddingRequest,
    ModelInfo,
)
from paws_ai.intelligence.providers.manager import AIProviderManager
from paws_ai.intelligence.providers.resources import assess_local_model_suitability
from paws_ai.intelligence.settings import LocalAISettings

logger = logging.getLogger(__name__)

DEFAULT_EMBEDDING_MODELS: dict[str, str] = {
    "ollama": "all-minilm",
    "openai": "text-embedding-3-small",
    "gemini": "text-embedding-004",
    "nvidia": "nvidia/nv-embedqa-e5-v5",
    "lmstudio": "text-embedding-nomic-embed-text-v1.5",
    "llamacpp": "nomic-embed-text",
}


def pack_embedding(vector: Sequence[float]) -> tuple[bytes, int]:
    """Encode a finite numeric vector as a compact little-endian float32 BLOB."""
    if not vector:
        raise ValueError("Embedding vector cannot be empty.")
    values = [float(item) for item in vector]
    if not all(math.isfinite(item) for item in values):
        raise ValueError("Embedding vector must contain only finite numbers.")
    arr = np.asarray(values, dtype="<f4")
    return arr.tobytes(), int(arr.shape[0])


def unpack_embedding(blob: bytes | None, expected_dim: int) -> np.ndarray | None:
    """Decode a little-endian float32 BLOB, returning None on invalid length."""
    if blob is None or expected_dim <= 0:
        return None
    if len(blob) != expected_dim * 4:
        return None
    return np.frombuffer(blob, dtype="<f4")


def resolve_embedding_target(preferences: LocalAISettings) -> tuple[str, str]:
    """Return ``(provider_id, model_name)`` without mutating privacy preferences."""
    provider_id = (
        preferences.embedding_provider_id.strip().lower()
        or preferences.provider_id.strip().lower()
    )
    model_name = preferences.embedding_model_name.strip() or DEFAULT_EMBEDDING_MODELS.get(
        provider_id, ""
    )
    return provider_id, model_name


@dataclass(frozen=True)
class EmbeddingOutcome:
    """Normalized result of an embedding request or safe unavailability fallback."""

    vectors: tuple[tuple[float, ...], ...] | None
    dimensions: int
    provider_id: str
    model: str
    latency_ms: float
    available: bool
    error: str = ""


class EmbeddingClient:
    """Requests embeddings via ``AIProviderManager`` with privacy and resource checks."""

    def __init__(self, provider_manager: AIProviderManager | None = None) -> None:
        self._provider_manager = provider_manager

    def embed_texts(
        self,
        texts: Sequence[str],
        preferences: LocalAISettings,
        *,
        timeout_seconds: float = 30.0,
    ) -> EmbeddingOutcome:
        """Embed a batch of derived texts, degrading cleanly on policy or model errors."""
        started = time.perf_counter()
        provider_id, model_name = resolve_embedding_target(preferences)
        if not texts:
            return EmbeddingOutcome(
                vectors=(),
                dimensions=0,
                provider_id=provider_id,
                model=model_name,
                latency_ms=0.0,
                available=False,
                error="No texts provided for embedding.",
            )
        if self._provider_manager is None:
            return EmbeddingOutcome(
                vectors=None,
                dimensions=0,
                provider_id=provider_id,
                model=model_name,
                latency_ms=0.0,
                available=False,
                error="No AI provider manager configured.",
            )
        if not model_name:
            return EmbeddingOutcome(
                vectors=None,
                dimensions=0,
                provider_id=provider_id,
                model="",
                latency_ms=0.0,
                available=False,
                error=f"No embedding model configured for provider '{provider_id}'.",
            )

        try:
            provider = self._provider_manager.validate_provider_access(provider_id)
            if not provider.capabilities.embeddings:
                return EmbeddingOutcome(
                    vectors=None,
                    dimensions=0,
                    provider_id=provider_id,
                    model=model_name,
                    latency_ms=(time.perf_counter() - started) * 1000.0,
                    available=False,
                    error=f"Provider '{provider_id}' does not advertise embedding support.",
                )

            if provider.capabilities.local_execution and provider.capabilities.model_inventory:
                models = provider.list_models(timeout_seconds=min(3.0, timeout_seconds))
                match = self._find_installed_model(models, model_name)
                if match is None:
                    return EmbeddingOutcome(
                        vectors=None,
                        dimensions=0,
                        provider_id=provider_id,
                        model=model_name,
                        latency_ms=(time.perf_counter() - started) * 1000.0,
                        available=False,
                        error=(
                            f"Embedding model '{model_name}' is not installed on "
                            f"'{provider_id}' (auto-download is disabled)."
                        ),
                    )
                suitability = assess_local_model_suitability(
                    match,
                    self._provider_manager._hardware_probe(),
                    num_ctx=512,
                )
                if not suitability.eligible:
                    return EmbeddingOutcome(
                        vectors=None,
                        dimensions=0,
                        provider_id=provider_id,
                        model=model_name,
                        latency_ms=(time.perf_counter() - started) * 1000.0,
                        available=False,
                        error=suitability.reason,
                    )

            response = self._provider_manager.embed(
                EmbeddingRequest(
                    model=model_name,
                    texts=tuple(texts),
                    timeout_seconds=timeout_seconds,
                ),
                provider_id=provider_id,
            )
        except AIProviderError as error:
            latency_ms = (time.perf_counter() - started) * 1000.0
            logger.debug(
                "memory stage=embed provider=%s model=%s available=false reason=%s",
                provider_id,
                model_name,
                type(error).__name__,
            )
            return EmbeddingOutcome(
                vectors=None,
                dimensions=0,
                provider_id=provider_id,
                model=model_name,
                latency_ms=latency_ms,
                available=False,
                error=str(error),
            )

        latency_ms = (time.perf_counter() - started) * 1000.0
        if len(response.vectors) != len(texts):
            return EmbeddingOutcome(
                vectors=None,
                dimensions=0,
                provider_id=response.provider_id,
                model=response.model,
                latency_ms=latency_ms,
                available=False,
                error="Embedding provider returned mismatched vector count.",
            )
        dim = response.dimensions
        if dim <= 0 or any(len(vec) != dim for vec in response.vectors):
            return EmbeddingOutcome(
                vectors=None,
                dimensions=0,
                provider_id=response.provider_id,
                model=response.model,
                latency_ms=latency_ms,
                available=False,
                error="Embedding provider returned inconsistent vector dimensions.",
            )
        for vec in response.vectors:
            if not all(math.isfinite(float(val)) for val in vec):
                return EmbeddingOutcome(
                    vectors=None,
                    dimensions=0,
                    provider_id=response.provider_id,
                    model=response.model,
                    latency_ms=latency_ms,
                    available=False,
                    error="Embedding provider returned non-finite vector values.",
                )
        return EmbeddingOutcome(
            vectors=response.vectors,
            dimensions=dim,
            provider_id=response.provider_id,
            model=response.model,
            latency_ms=latency_ms,
            available=True,
        )

    @staticmethod
    def _find_installed_model(
        models: Sequence[ModelInfo],
        target_name: str,
    ) -> ModelInfo | None:
        normalized = target_name.strip().lower()
        for model in models:
            candidate = model.name.strip().lower()
            if candidate == normalized:
                return model
            if candidate == f"{normalized}:latest":
                return model
        return None
