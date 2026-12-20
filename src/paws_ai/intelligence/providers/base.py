"""Provider-independent AI contracts, data structures, and error hierarchy."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, Protocol


class AIProviderError(RuntimeError):
    """Base error raised by any AI provider or the provider manager."""

    def __init__(
        self,
        message: str,
        *,
        provider_id: str = "",
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.provider_id = provider_id
        self.retryable = retryable


class ProviderUnavailableError(AIProviderError):
    """The configured provider endpoint could not be reached or returned 5xx."""

    def __init__(self, message: str, *, provider_id: str = "") -> None:
        super().__init__(message, provider_id=provider_id, retryable=True)


class AuthenticationError(AIProviderError):
    """API credentials were missing, invalid, or rejected by the provider."""

    def __init__(self, message: str, *, provider_id: str = "") -> None:
        super().__init__(message, provider_id=provider_id, retryable=False)


class RateLimitError(AIProviderError):
    """The provider throttled the request (e.g., HTTP 429)."""

    def __init__(
        self,
        message: str,
        *,
        provider_id: str = "",
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(message, provider_id=provider_id, retryable=True)
        self.retry_after_seconds = retry_after_seconds


class ModelNotFoundError(AIProviderError):
    """The requested model is not installed or unavailable on the provider."""

    def __init__(self, message: str, *, provider_id: str = "") -> None:
        super().__init__(message, provider_id=provider_id, retryable=False)


class InsufficientResourceError(AIProviderError):
    """Local hardware lacks sufficient free memory for the requested model."""

    def __init__(self, message: str, *, provider_id: str = "") -> None:
        super().__init__(message, provider_id=provider_id, retryable=False)


class InvalidResponseError(AIProviderError):
    """The provider returned malformed, oversized, or schema-invalid output."""

    def __init__(self, message: str, *, provider_id: str = "") -> None:
        super().__init__(message, provider_id=provider_id, retryable=False)


class CapabilityNotSupportedError(AIProviderError):
    """The provider does not declare support for the requested capability."""

    def __init__(self, message: str, *, provider_id: str = "") -> None:
        super().__init__(message, provider_id=provider_id, retryable=False)


class RequestCancelledError(AIProviderError):
    """An in-flight provider request was cancelled by the caller."""

    def __init__(self, message: str, *, provider_id: str = "") -> None:
        super().__init__(message, provider_id=provider_id, retryable=False)


class RequestTimeoutError(AIProviderError):
    """The provider request exceeded its configured timeout."""

    def __init__(self, message: str, *, provider_id: str = "") -> None:
        super().__init__(message, provider_id=provider_id, retryable=True)


class PrivacyPolicyError(AIProviderError):
    """The request was blocked by local-only or cloud-consent privacy policy."""

    def __init__(self, message: str, *, provider_id: str = "") -> None:
        super().__init__(message, provider_id=provider_id, retryable=False)


@dataclass(frozen=True)
class ProviderCapabilities:
    """Capabilities declared by an AI provider adapter."""

    text_generation: bool = False
    structured_json: bool = False
    embeddings: bool = False
    model_inventory: bool = False
    model_delete: bool = False
    local_execution: bool = True
    requires_api_key: bool = False


@dataclass(frozen=True)
class TokenUsage:
    """Optional token accounting returned by a provider."""

    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None


@dataclass(frozen=True)
class ModelInfo:
    """Provider-agnostic metadata describing an available model."""

    name: str
    size_bytes: int | None = None
    context_length: int | None = None
    local: bool = True
    digest: str = ""
    modified_at: str = ""


@dataclass(frozen=True)
class ProviderHealth:
    """Normalized health and inventory status for a provider."""

    provider_id: str
    available: bool
    version: str = ""
    models: tuple[ModelInfo, ...] = ()
    error: str = ""
    latency_ms: float | None = None


@dataclass(frozen=True)
class AIRequest:
    """Normalized text or structured-JSON generation request."""

    model: str
    system_prompt: str
    user_prompt: str
    temperature: float = 0.0
    max_output_tokens: int = 180
    num_ctx: int = 2048
    timeout_seconds: float = 45.0
    response_format: Literal["text", "json"] = "text"

    def __post_init__(self) -> None:
        if not isinstance(self.model, str) or not self.model.strip():
            raise ValueError("AIRequest.model must be a non-empty string.")
        if (
            isinstance(self.temperature, bool)
            or not math.isfinite(float(self.temperature))
            or float(self.temperature) < 0.0
        ):
            raise ValueError("AIRequest.temperature must be finite and >= 0.")
        if (
            isinstance(self.max_output_tokens, bool)
            or not isinstance(self.max_output_tokens, int)
            or self.max_output_tokens <= 0
        ):
            raise ValueError("AIRequest.max_output_tokens must be a positive integer.")
        if (
            isinstance(self.num_ctx, bool)
            or not isinstance(self.num_ctx, int)
            or self.num_ctx <= 0
        ):
            raise ValueError("AIRequest.num_ctx must be a positive integer.")
        if (
            isinstance(self.timeout_seconds, bool)
            or not math.isfinite(float(self.timeout_seconds))
            or float(self.timeout_seconds) <= 0.0
        ):
            raise ValueError("AIRequest.timeout_seconds must be finite and > 0.")
        if self.response_format not in {"text", "json"}:
            raise ValueError("AIRequest.response_format must be 'text' or 'json'.")


@dataclass(frozen=True)
class AIResponse:
    """Normalized response from text or structured-JSON generation."""

    text: str
    parsed_json: dict[str, object] | None
    latency_seconds: float
    provider_id: str
    model: str
    usage: TokenUsage = TokenUsage()


@dataclass(frozen=True)
class EmbeddingRequest:
    """Normalized embedding generation request."""

    model: str
    texts: tuple[str, ...]
    timeout_seconds: float = 30.0

    def __post_init__(self) -> None:
        if not isinstance(self.model, str) or not self.model.strip():
            raise ValueError("EmbeddingRequest.model must be a non-empty string.")
        if not self.texts:
            raise ValueError("EmbeddingRequest.texts must be non-empty.")
        if (
            isinstance(self.timeout_seconds, bool)
            or not math.isfinite(float(self.timeout_seconds))
            or float(self.timeout_seconds) <= 0.0
        ):
            raise ValueError("EmbeddingRequest.timeout_seconds must be finite and > 0.")


@dataclass(frozen=True)
class EmbeddingResponse:
    """Normalized embedding response."""

    vectors: tuple[tuple[float, ...], ...]
    dimensions: int
    provider_id: str
    model: str
    latency_seconds: float
    usage: TokenUsage = TokenUsage()


class AIProvider(Protocol):
    """Unified interface implemented by all local and cloud AI adapters."""

    @property
    def provider_id(self) -> str: ...

    @property
    def capabilities(self) -> ProviderCapabilities: ...

    def check_health(self, *, timeout_seconds: float = 3.0) -> ProviderHealth: ...

    def list_models(self, *, timeout_seconds: float = 3.0) -> tuple[ModelInfo, ...]: ...

    def generate(
        self,
        request: AIRequest,
        *,
        request_guard: Callable[[], bool] | None = None,
    ) -> AIResponse: ...

    def embed(self, request: EmbeddingRequest) -> EmbeddingResponse: ...

    def cancel_current_request(self) -> None: ...


def is_ai_provider(obj: object) -> bool:
    """Return True if ``obj`` declares the AIProvider interface on its class.

    Checking ``type(obj)`` prevents ``MagicMock`` objects from falsely matching
    duck-typed protocol checks in unit tests.
    """
    cls = type(obj)
    return (
        hasattr(cls, "provider_id")
        and hasattr(cls, "capabilities")
        and callable(getattr(cls, "generate", None))
        and callable(getattr(cls, "check_health", None))
    )
