"""Dedicated Google Gemini REST API provider using stdlib ``http.client``."""

from __future__ import annotations

import http.client
import json
import re
import threading
import time
from collections.abc import Callable, Mapping
from urllib.parse import quote, urlparse

from paws_ai.intelligence.providers.base import (
    AIProviderError,
    AIRequest,
    AIResponse,
    AuthenticationError,
    EmbeddingRequest,
    EmbeddingResponse,
    InvalidResponseError,
    ModelInfo,
    ModelNotFoundError,
    ProviderCapabilities,
    ProviderHealth,
    ProviderUnavailableError,
    RateLimitError,
    RequestCancelledError,
    RequestTimeoutError,
    TokenUsage,
)

DEFAULT_GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
_RESPONSE_LIMIT_BYTES = 8 * 1024 * 1024
_USER_AGENT = "PAWS-AI/0.2"
_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL | re.IGNORECASE)

_GEMINI_CAPABILITIES = ProviderCapabilities(
    text_generation=True,
    structured_json=True,
    embeddings=True,
    model_inventory=True,
    model_delete=False,
    local_execution=False,
    requires_api_key=True,
)


def _parse_gemini_endpoint(base_url: str) -> tuple[str, str, int, str]:
    raw = base_url.strip()
    if not raw:
        raise ValueError("Gemini base_url cannot be empty.")
    parsed = urlparse(raw)
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"}:
        raise ValueError("Gemini base_url must use http or https.")
    if not parsed.hostname:
        raise ValueError("Gemini base_url must include a host.")
    port = parsed.port if parsed.port is not None else (443 if scheme == "https" else 80)
    if not (1 <= port <= 65535):
        raise ValueError("Gemini base_url port must be between 1 and 65535.")
    path = parsed.path.rstrip("/") or "/v1beta"
    return scheme, parsed.hostname, port, path


def _clean_model_name(model: str) -> str:
    stripped = model.strip()
    if stripped.startswith("models/"):
        return stripped[len("models/") :]
    return stripped


def _parse_retry_after(header_value: str | None) -> float | None:
    if not header_value:
        return None
    try:
        parsed = float(header_value.strip())
    except ValueError:
        return None
    return parsed if parsed >= 0 else None


def _extract_json_object(raw_text: str) -> dict[str, object]:
    try:
        decoded = json.loads(raw_text)
    except json.JSONDecodeError:
        match = _FENCE_RE.match(raw_text)
        if not match:
            raise InvalidResponseError(
                "Gemini returned malformed JSON.",
                provider_id="gemini",
            ) from None
        try:
            decoded = json.loads(match.group(1))
        except json.JSONDecodeError as error:
            raise InvalidResponseError(
                "Gemini returned malformed JSON.",
                provider_id="gemini",
            ) from error
    if not isinstance(decoded, dict):
        raise InvalidResponseError(
            "Gemini JSON response must be an object.",
            provider_id="gemini",
        )
    return decoded


def _extract_usage(payload: Mapping[str, object]) -> TokenUsage:
    metadata = payload.get("usageMetadata")
    if not isinstance(metadata, Mapping):
        return TokenUsage()

    def _opt_int(key: str) -> int | None:
        value = metadata.get(key)
        return value if isinstance(value, int) and not isinstance(value, bool) else None

    prompt = _opt_int("promptTokenCount")
    completion = _opt_int("candidatesTokenCount")
    total = _opt_int("totalTokenCount")
    if total is None and prompt is not None and completion is not None:
        total = prompt + completion
    return TokenUsage(prompt_tokens=prompt, completion_tokens=completion, total_tokens=total)


def _extract_candidate_text(payload: Mapping[str, object]) -> str:
    candidates = payload.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise InvalidResponseError(
            "Gemini returned no response candidates.",
            provider_id="gemini",
        )
    first = candidates[0]
    content = first.get("content") if isinstance(first, Mapping) else None
    parts = content.get("parts") if isinstance(content, Mapping) else None
    if not isinstance(parts, list) or not parts:
        raise InvalidResponseError(
            "Gemini returned no response content parts.",
            provider_id="gemini",
        )
    texts = [
        part["text"]
        for part in parts
        if isinstance(part, Mapping) and isinstance(part.get("text"), str)
    ]
    if not texts:
        raise InvalidResponseError(
            "Gemini returned no text content.",
            provider_id="gemini",
        )
    return "".join(texts)


class GeminiProvider:
    """Adapter for Google's official Gemini REST API using ``x-goog-api-key`` auth."""

    def __init__(
        self,
        *,
        base_url: str = DEFAULT_GEMINI_BASE_URL,
        api_key: str | None = None,
        api_key_provider: Callable[[], str | None] | None = None,
        availability_timeout_seconds: float = 10.0,
        inference_timeout_seconds: float = 45.0,
    ) -> None:
        scheme, host, port, base_path = _parse_gemini_endpoint(base_url)
        self._scheme = scheme
        self._host = host
        self._port = port
        self._base_path = base_path
        self._static_api_key = api_key.strip() if isinstance(api_key, str) else None
        self._api_key_provider = api_key_provider
        self._availability_timeout_seconds = availability_timeout_seconds
        self._inference_timeout_seconds = inference_timeout_seconds
        self._active_connection: http.client.HTTPConnection | None = None
        self._connection_lock = threading.Lock()
        self._cancel_generation = 0

    def __repr__(self) -> str:
        return f"GeminiProvider(base_url={self.base_url!r})"

    @property
    def provider_id(self) -> str:
        return "gemini"

    @property
    def capabilities(self) -> ProviderCapabilities:
        return _GEMINI_CAPABILITIES

    @property
    def base_url(self) -> str:
        default_port = 443 if self._scheme == "https" else 80
        host_part = self._host if self._port == default_port else f"{self._host}:{self._port}"
        return f"{self._scheme}://{host_part}{self._base_path}"

    def _resolve_api_key(self) -> str:
        if self._api_key_provider is not None:
            raw = self._api_key_provider()
            if isinstance(raw, str) and raw.strip():
                return raw.strip()
        if self._static_api_key:
            return self._static_api_key
        raise AuthenticationError(
            "API credentials are missing for provider 'gemini'.",
            provider_id="gemini",
        )

    def check_health(self, *, timeout_seconds: float | None = None) -> ProviderHealth:
        started = time.perf_counter()
        timeout = self._availability_timeout_seconds if timeout_seconds is None else timeout_seconds
        try:
            models = self.list_models(timeout_seconds=timeout)
        except AIProviderError as error:
            latency_ms = max(0.0, (time.perf_counter() - started) * 1000.0)
            return ProviderHealth(
                provider_id="gemini",
                available=False,
                error=str(error),
                latency_ms=latency_ms,
            )
        latency_ms = max(0.0, (time.perf_counter() - started) * 1000.0)
        return ProviderHealth(
            provider_id="gemini",
            available=True,
            models=models,
            latency_ms=latency_ms,
        )

    def list_models(self, *, timeout_seconds: float | None = None) -> tuple[ModelInfo, ...]:
        timeout = self._availability_timeout_seconds if timeout_seconds is None else timeout_seconds
        payload = self._request_json(
            "GET",
            f"{self._base_path}/models",
            timeout=timeout,
        )
        rows = payload.get("models")
        if not isinstance(rows, list):
            raise InvalidResponseError(
                "Gemini returned an invalid model inventory.",
                provider_id="gemini",
            )
        models: list[ModelInfo] = []
        for row in rows:
            if not isinstance(row, Mapping):
                continue
            raw_name = row.get("name")
            if not isinstance(raw_name, str) or not raw_name.strip():
                continue
            methods = row.get("supportedGenerationMethods")
            if isinstance(methods, list) and "generateContent" not in methods:
                continue
            ctx_raw = row.get("inputTokenLimit")
            context_length = (
                ctx_raw
                if isinstance(ctx_raw, int) and not isinstance(ctx_raw, bool) and ctx_raw > 0
                else None
            )
            models.append(
                ModelInfo(
                    name=_clean_model_name(raw_name),
                    size_bytes=None,
                    context_length=context_length,
                    local=False,
                )
            )
        return tuple(models)

    def generate(
        self,
        request: AIRequest,
        *,
        request_guard: Callable[[], bool] | None = None,
    ) -> AIResponse:
        started = time.monotonic()
        with self._connection_lock:
            generation = self._cancel_generation

        model_slug = quote(_clean_model_name(request.model), safe="-._")
        generation_config: dict[str, object] = {
            "temperature": request.temperature,
            "maxOutputTokens": request.max_output_tokens,
        }
        if request.response_format == "json":
            generation_config["responseMimeType"] = "application/json"

        payload: dict[str, object] = {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": request.user_prompt}],
                }
            ],
            "generationConfig": generation_config,
        }
        if request.system_prompt:
            payload["systemInstruction"] = {"parts": [{"text": request.system_prompt}]}

        timeout = (
            request.timeout_seconds
            if request.timeout_seconds > 0
            else self._inference_timeout_seconds
        )
        try:
            response = self._request_json(
                "POST",
                f"{self._base_path}/models/{model_slug}:generateContent",
                payload,
                timeout=timeout,
                request_guard=request_guard,
            )
        except AIProviderError as error:
            with self._connection_lock:
                cancelled = generation != self._cancel_generation
            if cancelled:
                raise RequestCancelledError(
                    "Request to 'gemini' was cancelled.",
                    provider_id="gemini",
                ) from error
            raise

        text = _extract_candidate_text(response)
        parsed_json = _extract_json_object(text) if request.response_format == "json" else None
        return AIResponse(
            text=text,
            parsed_json=parsed_json,
            latency_seconds=max(0.0, time.monotonic() - started),
            provider_id="gemini",
            model=request.model,
            usage=_extract_usage(response),
        )

    def embed(self, request: EmbeddingRequest) -> EmbeddingResponse:
        started = time.monotonic()
        clean_model = _clean_model_name(request.model)
        model_slug = quote(clean_model, safe="-._")
        if len(request.texts) == 1:
            payload: dict[str, object] = {
                "model": f"models/{clean_model}",
                "content": {"parts": [{"text": request.texts[0]}]},
            }
            response = self._request_json(
                "POST",
                f"{self._base_path}/models/{model_slug}:embedContent",
                payload,
                timeout=request.timeout_seconds,
            )
            embedding = response.get("embedding")
            values = embedding.get("values") if isinstance(embedding, Mapping) else None
            if not isinstance(values, list) or not values:
                raise InvalidResponseError(
                    "Gemini returned an invalid embedding vector.",
                    provider_id="gemini",
                )
            vectors: tuple[tuple[float, ...], ...] = (_parse_vector(values),)
        else:
            batch_payload = {
                "requests": [
                    {
                        "model": f"models/{clean_model}",
                        "content": {"parts": [{"text": text}]},
                    }
                    for text in request.texts
                ]
            }
            response = self._request_json(
                "POST",
                f"{self._base_path}/models/{model_slug}:batchEmbedContents",
                batch_payload,
                timeout=request.timeout_seconds,
            )
            rows = response.get("embeddings")
            if not isinstance(rows, list) or not rows:
                raise InvalidResponseError(
                    "Gemini returned invalid batch embedding vectors.",
                    provider_id="gemini",
                )
            parsed_vectors: list[tuple[float, ...]] = []
            for row in rows:
                values = row.get("values") if isinstance(row, Mapping) else None
                if not isinstance(values, list) or not values:
                    raise InvalidResponseError(
                        "Gemini returned an invalid batch embedding row.",
                        provider_id="gemini",
                    )
                parsed_vectors.append(_parse_vector(values))
            vectors = tuple(parsed_vectors)

        return EmbeddingResponse(
            vectors=vectors,
            dimensions=len(vectors[0]),
            provider_id="gemini",
            model=request.model,
            latency_seconds=max(0.0, time.monotonic() - started),
            usage=_extract_usage(response),
        )

    def cancel_current_request(self) -> None:
        with self._connection_lock:
            self._cancel_generation += 1
            connection = self._active_connection
        if connection is not None:
            connection.close()

    def _create_connection(self, timeout: float) -> http.client.HTTPConnection:
        if self._scheme == "https":
            return http.client.HTTPSConnection(self._host, self._port, timeout=timeout)
        return http.client.HTTPConnection(self._host, self._port, timeout=timeout)

    def _request_json(
        self,
        method: str,
        path: str,
        payload: Mapping[str, object] | None = None,
        *,
        timeout: float,
        request_guard: Callable[[], bool] | None = None,
    ) -> dict[str, object]:
        api_key = self._resolve_api_key()
        body = (
            json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        )
        connection = self._create_connection(timeout)
        with self._connection_lock:
            self._active_connection = connection
        try:
            if request_guard is not None and not request_guard():
                raise RequestCancelledError(
                    "Request to 'gemini' was cancelled.",
                    provider_id="gemini",
                )
            headers = {
                "Accept": "application/json",
                "User-Agent": _USER_AGENT,
                "x-goog-api-key": api_key,
            }
            if body is not None:
                headers["Content-Type"] = "application/json"
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            status = response.status
            if status in (401, 403):
                raise AuthenticationError(
                    f"Authentication failed for provider 'gemini' (HTTP {status}).",
                    provider_id="gemini",
                )
            if status == 404:
                raise ModelNotFoundError(
                    "Resource or model not found on 'gemini' (HTTP 404).",
                    provider_id="gemini",
                )
            if status == 429:
                retry_after = _parse_retry_after(response.getheader("Retry-After"))
                raise RateLimitError(
                    "Rate limit exceeded for provider 'gemini' (HTTP 429).",
                    provider_id="gemini",
                    retry_after_seconds=retry_after,
                )
            if status in (400, 422):
                err_snippet = ""
                try:
                    err_snippet = response.read(4096).decode("utf-8", errors="ignore")
                except OSError:
                    err_snippet = ""
                err_lower = err_snippet.lower()
                if "api_key_invalid" in err_lower or "api key" in err_lower:
                    raise AuthenticationError(
                        "Authentication failed for provider 'gemini': invalid API key.",
                        provider_id="gemini",
                    )
                raise InvalidResponseError(
                    f"Provider 'gemini' rejected the request (HTTP {status}).",
                    provider_id="gemini",
                )
            if status < 200 or status >= 300:
                raise ProviderUnavailableError(
                    f"Provider 'gemini' request failed with HTTP {status}.",
                    provider_id="gemini",
                )
            response_body = response.read(_RESPONSE_LIMIT_BYTES + 1)
            if len(response_body) > _RESPONSE_LIMIT_BYTES:
                raise InvalidResponseError(
                    "Gemini response exceeded the size limit.",
                    provider_id="gemini",
                )
            try:
                decoded = json.loads(response_body)
            except json.JSONDecodeError as error:
                raise InvalidResponseError(
                    "Gemini returned malformed JSON.",
                    provider_id="gemini",
                ) from error
            if not isinstance(decoded, dict):
                raise InvalidResponseError(
                    "Gemini response must be a JSON object.",
                    provider_id="gemini",
                )
            return decoded
        except TimeoutError as error:
            raise RequestTimeoutError(
                f"Provider 'gemini' request failed: {type(error).__name__}.",
                provider_id="gemini",
            ) from error
        except (OSError, http.client.HTTPException) as error:
            raise ProviderUnavailableError(
                f"Provider 'gemini' request failed: {type(error).__name__}.",
                provider_id="gemini",
            ) from error
        finally:
            with self._connection_lock:
                if self._active_connection is connection:
                    self._active_connection = None
            connection.close()


def _parse_vector(values: list[object]) -> tuple[float, ...]:
    result: list[float] = []
    for item in values:
        if isinstance(item, bool) or not isinstance(item, (int, float, str)):
            raise InvalidResponseError(
                "Gemini embedding vector must contain numeric values.",
                provider_id="gemini",
            )
        try:
            result.append(float(item))
        except ValueError as error:
            raise InvalidResponseError(
                "Gemini embedding vector must contain numeric values.",
                provider_id="gemini",
            ) from error
    return tuple(result)


__all__ = ["DEFAULT_GEMINI_BASE_URL", "GeminiProvider"]
