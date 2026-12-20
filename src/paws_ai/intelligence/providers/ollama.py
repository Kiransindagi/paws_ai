"""Ollama local AI provider implementing the unified ``AIProvider`` contract."""

from __future__ import annotations

import http.client
import json
import logging
import re
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from urllib.parse import urlparse

from paws_ai.intelligence.classification.classifier import strip_thinking_blocks
from paws_ai.intelligence.providers.base import (
    AIProviderError,
    AIRequest,
    AIResponse,
    EmbeddingRequest,
    EmbeddingResponse,
    InvalidResponseError,
    ModelInfo,
    ModelNotFoundError,
    ProviderCapabilities,
    ProviderHealth,
    ProviderUnavailableError,
    RequestCancelledError,
    RequestTimeoutError,
    TokenUsage,
)
from paws_ai.intelligence.providers.resources import available_system_memory_bytes

logger = logging.getLogger(__name__)

_RESPONSE_LIMIT_BYTES = 512 * 1024
_DEFAULT_HOST = "127.0.0.1"
_DEFAULT_PORT = 11434

_OLLAMA_CAPABILITIES = ProviderCapabilities(
    text_generation=True,
    structured_json=True,
    embeddings=True,
    model_inventory=True,
    model_delete=True,
    local_execution=True,
    requires_api_key=False,
)


class LocalAIError(AIProviderError):
    """A local Ollama runtime or inference request failed."""

    def __init__(
        self,
        message: str,
        *,
        provider_id: str = "ollama",
        retryable: bool = False,
    ) -> None:
        super().__init__(message, provider_id=provider_id, retryable=retryable)


class InferenceCancelled(RequestCancelledError, LocalAIError):
    """An in-flight Ollama request was cancelled."""

    def __init__(self, message: str, *, provider_id: str = "ollama") -> None:
        super().__init__(message, provider_id=provider_id)


class OllamaTimeoutError(RequestTimeoutError, LocalAIError):
    """An Ollama HTTP request timed out."""

    def __init__(self, message: str, *, provider_id: str = "ollama") -> None:
        super().__init__(message, provider_id=provider_id)


class OllamaUnavailableError(ProviderUnavailableError, LocalAIError):
    """The Ollama HTTP endpoint could not be reached or returned an error status."""

    def __init__(
        self,
        message: str,
        *,
        provider_id: str = "ollama",
        retryable: bool = True,
    ) -> None:
        super().__init__(message, provider_id=provider_id)
        self.retryable = retryable


class OllamaModelNotFoundError(ModelNotFoundError, LocalAIError):
    """The requested model was not found in Ollama (HTTP 404)."""

    def __init__(self, message: str, *, provider_id: str = "ollama") -> None:
        super().__init__(message, provider_id=provider_id)


class OllamaInvalidResponseError(InvalidResponseError, LocalAIError):
    """Ollama returned malformed, oversized, or schema-invalid data."""

    def __init__(self, message: str, *, provider_id: str = "ollama") -> None:
        super().__init__(message, provider_id=provider_id)


@dataclass(frozen=True)
class LocalModel:
    name: str
    size_bytes: int
    digest: str = ""
    modified_at: str = ""


@dataclass(frozen=True)
class LoadedModel:
    name: str
    size_bytes: int
    vram_bytes: int


@dataclass(frozen=True)
class RuntimeStatus:
    available: bool
    version: str = ""
    models: tuple[LocalModel, ...] = ()
    loaded_models: tuple[LoadedModel, ...] = ()
    error: str = ""


@dataclass(frozen=True)
class InferenceResponse:
    result: dict[str, object]
    latency_seconds: float


_BARE_HOST_PORT_RE = re.compile(r"^(\[[0-9a-fA-F:]+\]|[A-Za-z0-9.-]+)(:\d+)?(/.*)?$")


def normalize_http_base_url(base_url: str) -> str:
    """Prepend ``http://`` to bare ``host[:port][/path]`` local endpoints."""
    raw = base_url.strip()
    if raw and "://" not in raw and _BARE_HOST_PORT_RE.fullmatch(raw):
        return f"http://{raw}"
    return raw


def _parse_base_url(base_url: str) -> tuple[str, int]:
    parsed = urlparse(normalize_http_base_url(base_url))
    if parsed.scheme != "http":
        raise ValueError("Ollama base_url must use the http scheme.")
    if not parsed.hostname:
        raise ValueError("Ollama base_url must include a host.")
    port = parsed.port if parsed.port is not None else _DEFAULT_PORT
    if not (1 <= port <= 65535):
        raise ValueError("Ollama base_url port must be between 1 and 65535.")
    return parsed.hostname, port


def _extract_token_usage(payload: Mapping[str, object]) -> TokenUsage:
    prompt_raw = payload.get("prompt_eval_count")
    completion_raw = payload.get("eval_count")
    prompt = (
        prompt_raw if isinstance(prompt_raw, int) and not isinstance(prompt_raw, bool) else None
    )
    completion = (
        completion_raw
        if isinstance(completion_raw, int) and not isinstance(completion_raw, bool)
        else None
    )
    total = prompt + completion if prompt is not None and completion is not None else None
    return TokenUsage(prompt_tokens=prompt, completion_tokens=completion, total_tokens=total)


class OllamaProvider:
    """Talk to Ollama over a configurable loopback/local HTTP endpoint."""

    _HOST = _DEFAULT_HOST
    _PORT = _DEFAULT_PORT

    def __init__(
        self,
        availability_timeout_seconds: float = 5.0,
        inference_timeout_seconds: float = 45.0,
        *,
        host: str | None = None,
        port: int | None = None,
        base_url: str | None = None,
    ) -> None:
        if base_url is not None and base_url.strip():
            resolved_host, resolved_port = _parse_base_url(base_url)
        else:
            resolved_host = self._HOST if host is None else host.strip()
            resolved_port = self._PORT if port is None else port
            if not resolved_host:
                raise ValueError("Ollama host must be non-empty.")
            if not (1 <= resolved_port <= 65535):
                raise ValueError("Ollama port must be between 1 and 65535.")
        self._host = resolved_host
        self._port = resolved_port
        self._availability_timeout_seconds = availability_timeout_seconds
        self._inference_timeout_seconds = inference_timeout_seconds
        self._active_connection: http.client.HTTPConnection | None = None
        self._connection_lock = threading.Lock()
        self._cancel_generation = 0

    @property
    def provider_id(self) -> str:
        return "ollama"

    @property
    def capabilities(self) -> ProviderCapabilities:
        return _OLLAMA_CAPABILITIES

    @property
    def base_url(self) -> str:
        host = (
            f"[{self._host}]"
            if ":" in self._host and not self._host.startswith("[")
            else self._host
        )
        return f"http://{host}:{self._port}"

    def check_health(self, *, timeout_seconds: float | None = None) -> ProviderHealth:
        started = time.perf_counter()
        timeout = self._availability_timeout_seconds if timeout_seconds is None else timeout_seconds
        status = self.check_runtime(timeout_seconds=timeout)
        latency_ms = max(0.0, (time.perf_counter() - started) * 1000.0)
        models = tuple(
            ModelInfo(
                name=model.name,
                size_bytes=model.size_bytes,
                local=True,
                digest=model.digest,
                modified_at=model.modified_at,
            )
            for model in status.models
        )
        return ProviderHealth(
            provider_id=self.provider_id,
            available=status.available,
            version=status.version,
            models=models,
            error=status.error,
            latency_ms=latency_ms,
        )

    def list_models(self, *, timeout_seconds: float | None = None) -> tuple[ModelInfo, ...]:
        timeout = self._availability_timeout_seconds if timeout_seconds is None else timeout_seconds
        tags_payload = self._request_json("GET", "/api/tags", timeout=timeout)
        model_rows = tags_payload.get("models", [])
        if not isinstance(model_rows, list):
            raise OllamaInvalidResponseError("Ollama returned an invalid runtime inventory.")
        parsed = tuple(self._parse_model(row) for row in model_rows)
        return tuple(
            ModelInfo(
                name=model.name,
                size_bytes=model.size_bytes,
                local=True,
                digest=model.digest,
                modified_at=model.modified_at,
            )
            for model in parsed
        )

    def check_runtime(self, *, timeout_seconds: float | None = None) -> RuntimeStatus:
        timeout = self._availability_timeout_seconds if timeout_seconds is None else timeout_seconds
        try:
            version_payload = self._request_json("GET", "/api/version", timeout=timeout)
            tags_payload = self._request_json("GET", "/api/tags", timeout=timeout)
            version = version_payload.get("version")
            model_rows = tags_payload.get("models", [])
            if not isinstance(version, str) or not isinstance(model_rows, list):
                raise OllamaInvalidResponseError("Ollama returned an invalid runtime inventory.")
            parsed_models = tuple(self._parse_model(row) for row in model_rows)
        except LocalAIError as error:
            return RuntimeStatus(available=False, error=str(error))

        # /api/ps is advisory (loaded-model status); never mark the server disconnected if it lags.
        loaded_models: tuple[LoadedModel, ...] = ()
        try:
            ps_payload = self._request_json("GET", "/api/ps", timeout=timeout)
            loaded_rows = ps_payload.get("models", [])
            if isinstance(loaded_rows, list):
                loaded_models = tuple(self._parse_loaded_model(row) for row in loaded_rows)
        except LocalAIError:
            logger.debug("Ollama /api/ps check failed; server remains reachable.")

        return RuntimeStatus(
            available=True,
            version=version,
            models=parsed_models,
            loaded_models=loaded_models,
        )

    def generate(
        self,
        request: AIRequest,
        *,
        request_guard: Callable[[], bool] | None = None,
    ) -> AIResponse:
        started = time.monotonic()
        with self._connection_lock:
            generation = self._cancel_generation
        payload: dict[str, object] = {
            "model": request.model,
            "messages": [
                {"role": "system", "content": request.system_prompt},
                {"role": "user", "content": request.user_prompt},
            ],
            "stream": False,
            "think": False,
            "keep_alive": "30s",
            "options": {
                "temperature": request.temperature,
                "num_ctx": request.num_ctx,
                "num_predict": request.max_output_tokens,
            },
        }
        if request.response_format == "json":
            payload["format"] = "json"
        try:
            response = self._request_json(
                "POST",
                "/api/chat",
                payload,
                timeout=request.timeout_seconds,
                request_guard=request_guard,
            )
        except LocalAIError as error:
            with self._connection_lock:
                cancelled = generation != self._cancel_generation
            if cancelled:
                raise InferenceCancelled("Local inference was cancelled.") from error
            raise

        message = response.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str):
            raise OllamaInvalidResponseError("Ollama returned no structured message content.")

        parsed_json: dict[str, object] | None = None
        if request.response_format == "json":
            cleaned = strip_thinking_blocks(content)
            try:
                decoded = json.loads(cleaned)
            except json.JSONDecodeError as error:
                raise OllamaInvalidResponseError("Ollama returned malformed JSON.") from error
            if not isinstance(decoded, dict):
                raise OllamaInvalidResponseError("Ollama response must be a JSON object.")
            parsed_json = decoded

        return AIResponse(
            text=content,
            parsed_json=parsed_json,
            latency_seconds=max(0.0, time.monotonic() - started),
            provider_id=self.provider_id,
            model=request.model,
            usage=_extract_token_usage(response),
        )

    def embed(self, request: EmbeddingRequest) -> EmbeddingResponse:
        started = time.monotonic()
        payload = {
            "model": request.model,
            "input": list(request.texts),
        }
        response = self._request_json(
            "POST",
            "/api/embed",
            payload,
            timeout=request.timeout_seconds,
        )
        raw_vectors = response.get("embeddings")
        if not isinstance(raw_vectors, list) or not raw_vectors:
            raise OllamaInvalidResponseError("Ollama returned invalid embedding vectors.")
        vectors: list[tuple[float, ...]] = []
        for row in raw_vectors:
            if not isinstance(row, list) or not row:
                raise OllamaInvalidResponseError("Ollama returned an invalid embedding row.")
            try:
                vectors.append(tuple(float(item) for item in row))
            except (TypeError, ValueError) as error:
                raise OllamaInvalidResponseError(
                    "Ollama embedding vector must contain numeric values."
                ) from error
        dimensions = len(vectors[0])
        return EmbeddingResponse(
            vectors=tuple(vectors),
            dimensions=dimensions,
            provider_id=self.provider_id,
            model=request.model,
            latency_seconds=max(0.0, time.monotonic() - started),
            usage=_extract_token_usage(response),
        )

    def chat_json(
        self,
        model_name: str,
        system_prompt: str,
        user_prompt: str,
        *,
        request_guard: Callable[[], bool] | None = None,
    ) -> InferenceResponse:
        if not model_name.strip():
            raise ValueError("An installed model name is required.")
        response = self.generate(
            AIRequest(
                model=model_name,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                temperature=0.0,
                max_output_tokens=180,
                num_ctx=2048,
                timeout_seconds=self._inference_timeout_seconds,
                response_format="json",
            ),
            request_guard=request_guard,
        )
        if response.parsed_json is None:
            raise OllamaInvalidResponseError("Ollama returned no structured message content.")
        return InferenceResponse(response.parsed_json, response.latency_seconds)

    def cancel_current_request(self) -> None:
        with self._connection_lock:
            self._cancel_generation += 1
            connection = self._active_connection
        if connection is not None:
            connection.close()

    def _request_json(
        self,
        method: str,
        path: str,
        payload: Mapping[str, object] | None = None,
        *,
        timeout: float,
        request_guard: Callable[[], bool] | None = None,
    ) -> dict[str, object]:
        body = (
            json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        )
        connection = http.client.HTTPConnection(
            self._host,
            self._port,
            timeout=timeout,
        )
        with self._connection_lock:
            self._active_connection = connection
        try:
            if request_guard is not None and not request_guard():
                raise InferenceCancelled("Local inference was cancelled.")
            headers = {"Accept": "application/json"}
            if body is not None:
                headers["Content-Type"] = "application/json"
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            if response.status == 404:
                raise OllamaModelNotFoundError(
                    f"Local Ollama request failed with HTTP {response.status}."
                )
            if response.status < 200 or response.status >= 300:
                raise OllamaUnavailableError(
                    f"Local Ollama request failed with HTTP {response.status}.",
                    retryable=response.status >= 500,
                )
            response_body = response.read(_RESPONSE_LIMIT_BYTES + 1)
            if len(response_body) > _RESPONSE_LIMIT_BYTES:
                raise OllamaInvalidResponseError("Ollama response exceeded the size limit.")
            try:
                result = json.loads(response_body)
            except json.JSONDecodeError as error:
                raise OllamaInvalidResponseError("Ollama returned malformed JSON.") from error
            if not isinstance(result, dict):
                raise OllamaInvalidResponseError("Ollama response must be a JSON object.")
            return result
        except TimeoutError as error:
            raise OllamaTimeoutError(
                f"Local Ollama request failed: {type(error).__name__}."
            ) from error
        except (OSError, http.client.HTTPException) as error:
            raise OllamaUnavailableError(
                f"Local Ollama request failed: {type(error).__name__}."
            ) from error
        finally:
            with self._connection_lock:
                if self._active_connection is connection:
                    self._active_connection = None
            connection.close()

    def delete_model(self, model_name: str, installed_names: tuple[str, ...]) -> None:
        """Remove a model that is already installed. Refuses names not in the inventory."""
        if model_name not in installed_names:
            raise OllamaModelNotFoundError(
                "Only models currently installed in Ollama can be removed."
            )
        self._request_json(
            "DELETE",
            "/api/delete",
            {"model": model_name},
            timeout=self._availability_timeout_seconds,
        )

    @staticmethod
    def _parse_model(row: object) -> LocalModel:
        if not isinstance(row, dict):
            raise OllamaInvalidResponseError("Ollama returned an invalid model record.")
        name = row.get("name")
        size = row.get("size", 0)
        digest = row.get("digest", "")
        modified_at = row.get("modified_at", "")
        if (
            not isinstance(name, str)
            or not name
            or isinstance(size, bool)
            or not isinstance(size, int)
            or size < 0
            or not isinstance(digest, str)
            or not isinstance(modified_at, str)
        ):
            raise OllamaInvalidResponseError("Ollama returned invalid model metadata.")
        return LocalModel(name, size, digest, modified_at)

    @staticmethod
    def _parse_loaded_model(row: object) -> LoadedModel:
        if not isinstance(row, dict):
            raise OllamaInvalidResponseError("Ollama returned an invalid loaded-model record.")
        name = row.get("name")
        size = row.get("size", 0)
        vram_size = row.get("size_vram", 0)
        if (
            not isinstance(name, str)
            or isinstance(size, bool)
            or not isinstance(size, int)
            or size < 0
            or isinstance(vram_size, bool)
            or not isinstance(vram_size, int)
            or vram_size < 0
        ):
            raise OllamaInvalidResponseError("Ollama returned invalid loaded-model metadata.")
        return LoadedModel(name, size, vram_size)


LocalAIProvider = OllamaProvider

__all__ = [
    "InferenceCancelled",
    "InferenceResponse",
    "LoadedModel",
    "LocalAIError",
    "LocalAIProvider",
    "LocalModel",
    "OllamaInvalidResponseError",
    "OllamaModelNotFoundError",
    "OllamaProvider",
    "OllamaTimeoutError",
    "OllamaUnavailableError",
    "RuntimeStatus",
    "available_system_memory_bytes",
]
