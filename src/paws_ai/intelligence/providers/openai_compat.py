"""Reusable OpenAI-compatible HTTP adapter for cloud and local LLM endpoints.

Supports OpenAI API, NVIDIA NIM, LM Studio, llama.cpp server, and custom
OpenAI-compatible endpoints using Python stdlib ``http.client`` with zero
extra SDK dependencies.
"""

from __future__ import annotations

import http.client
import ipaddress
import json
import logging
import re
import threading
import time
from collections.abc import Callable, Mapping
from urllib.parse import urlparse

from paws_ai.intelligence.classification.classifier import strip_thinking_blocks
from paws_ai.intelligence.providers.base import (
    AIProviderError,
    AIRequest,
    AIResponse,
    AuthenticationError,
    CapabilityNotSupportedError,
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

logger = logging.getLogger(__name__)

_RESPONSE_LIMIT_BYTES = 12 * 1024 * 1024
_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL | re.IGNORECASE)
_USER_AGENT = "PAWS-AI/0.2"

DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"
DEFAULT_GROQ_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_LMSTUDIO_BASE_URL = "http://127.0.0.1:1234/v1"
DEFAULT_LLAMACPP_BASE_URL = "http://127.0.0.1:8080/v1"
DEFAULT_CUSTOM_OPENAI_BASE_URL = "http://127.0.0.1:8000/v1"


def is_local_endpoint_url(base_url: str) -> bool:
    """Return True if ``base_url`` points to localhost or a private LAN host."""
    raw = (base_url or "").strip()
    if not raw:
        return True
    if "://" not in raw and _BARE_HOST_PORT_RE.fullmatch(raw):
        raw = f"http://{raw}"
    host = (urlparse(raw).hostname or "").strip().lower().rstrip(".")
    if not host or host == "localhost" or host.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return bool(ip.is_loopback or ip.is_private or ip.is_unspecified or ip.is_link_local)


_BARE_HOST_PORT_RE = re.compile(r"^(\[[0-9a-fA-F:]+\]|[A-Za-z0-9.-]+)(:\d+)?(/.*)?$")


def _parse_endpoint(
    base_url: str,
    *,
    default_v1_if_empty: bool = True,
) -> tuple[str, str, int, str]:
    """Validate and split an OpenAI-compatible base URL."""
    raw = base_url.strip()
    if not raw:
        raise ValueError("Provider base_url cannot be empty.")
    if "://" not in raw and _BARE_HOST_PORT_RE.fullmatch(raw):
        raw = f"http://{raw}"
    parsed = urlparse(raw)
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"}:
        raise ValueError("Provider base_url must use http or https.")
    if not parsed.hostname:
        raise ValueError("Provider base_url must include a host.")
    port = parsed.port if parsed.port is not None else (443 if scheme == "https" else 80)
    if not (1 <= port <= 65535):
        raise ValueError("Provider base_url port must be between 1 and 65535.")
    path = parsed.path.rstrip("/")
    if not path and default_v1_if_empty:
        path = "/v1"
    return scheme, parsed.hostname, port, path


def _join_api_path(base_path: str, suffix: str) -> str:
    clean_base = base_path.rstrip("/")
    clean_suffix = suffix if suffix.startswith("/") else f"/{suffix}"
    return f"{clean_base}{clean_suffix}"


def _parse_retry_after(header_value: str | None) -> float | None:
    if not header_value:
        return None
    try:
        parsed = float(header_value.strip())
    except ValueError:
        return None
    return parsed if parsed >= 0 else None


def _extract_json_object(raw_text: str, *, provider_id: str) -> dict[str, object]:
    cleaned = strip_thinking_blocks(raw_text)
    candidates = [cleaned]
    match = _FENCE_RE.match(cleaned)
    if match:
        candidates.insert(0, match.group(1).strip())
    first_brace = cleaned.find("{")
    last_brace = cleaned.rfind("}")
    if first_brace >= 0 and last_brace > first_brace:
        candidates.append(cleaned[first_brace : last_brace + 1])

    decoded: object = None
    parsed = False
    for candidate in candidates:
        try:
            decoded = json.loads(candidate)
            parsed = True
            break
        except json.JSONDecodeError:
            continue
    if not parsed:
        raise InvalidResponseError(
            f"Provider '{provider_id}' returned malformed JSON.",
            provider_id=provider_id,
        )
    if not isinstance(decoded, dict):
        raise InvalidResponseError(
            f"Provider '{provider_id}' JSON response must be an object.",
            provider_id=provider_id,
        )
    return decoded


def _extract_token_usage(payload: Mapping[str, object]) -> TokenUsage:
    usage = payload.get("usage")
    if not isinstance(usage, Mapping):
        return TokenUsage()

    def _opt_int(key: str) -> int | None:
        value = usage.get(key)
        return value if isinstance(value, int) and not isinstance(value, bool) else None

    prompt = _opt_int("prompt_tokens")
    completion = _opt_int("completion_tokens")
    total = _opt_int("total_tokens")
    if total is None and prompt is not None and completion is not None:
        total = prompt + completion
    return TokenUsage(prompt_tokens=prompt, completion_tokens=completion, total_tokens=total)


def _extract_message_text(payload: Mapping[str, object], *, provider_id: str) -> str:
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise InvalidResponseError(
            f"Provider '{provider_id}' returned no completion choices.",
            provider_id=provider_id,
        )
    first = choices[0]
    message = first.get("message") if isinstance(first, Mapping) else None
    content = message.get("content") if isinstance(message, Mapping) else None
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, Mapping) and item.get("type") == "text":
                text = item.get("text")
                if isinstance(text, str):
                    parts.append(text)
        if parts:
            return "".join(parts)
    raise InvalidResponseError(
        f"Provider '{provider_id}' returned no message text content.",
        provider_id=provider_id,
    )


def _parse_model_row(row: object, *, local: bool) -> ModelInfo | None:
    if not isinstance(row, Mapping):
        return None
    raw_name = row.get("id") or row.get("name") or row.get("model")
    if not isinstance(raw_name, str) or not raw_name.strip():
        return None
    meta = row.get("meta") if isinstance(row.get("meta"), Mapping) else {}
    raw_size = row.get("size_bytes")
    if raw_size is None:
        raw_size = row.get("size")
    if raw_size is None and isinstance(meta, Mapping):
        raw_size = meta.get("size")
    size_bytes: int | None = (
        raw_size
        if isinstance(raw_size, int) and not isinstance(raw_size, bool) and raw_size > 0
        else None
    )
    raw_ctx = row.get("context_length")
    if raw_ctx is None:
        raw_ctx = row.get("max_context_length")
    if raw_ctx is None and isinstance(meta, Mapping):
        raw_ctx = meta.get("n_ctx_train") or meta.get("n_ctx")
    context_length: int | None = (
        raw_ctx
        if isinstance(raw_ctx, int) and not isinstance(raw_ctx, bool) and raw_ctx > 0
        else None
    )
    return ModelInfo(
        name=raw_name.strip(),
        size_bytes=size_bytes,
        context_length=context_length,
        local=local,
    )


class _ResponseFormatRejectedError(InvalidResponseError):
    """Internal marker when a server rejects ``response_format`` with HTTP 400/422."""


class OpenAICompatibleProvider:
    """Reusable adapter for any OpenAI-compatible HTTP/HTTPS endpoint."""

    def __init__(
        self,
        provider_id: str,
        base_url: str,
        capabilities: ProviderCapabilities,
        *,
        api_key: str | None = None,
        api_key_provider: Callable[[], str | None] | None = None,
        availability_timeout_seconds: float = 3.0,
        inference_timeout_seconds: float = 45.0,
        send_response_format: bool = True,
        extra_headers: Mapping[str, str] | None = None,
    ) -> None:
        if not isinstance(provider_id, str) or not provider_id.strip():
            raise ValueError("provider_id must be a non-empty string.")
        scheme, host, port, base_path = _parse_endpoint(base_url)
        self._provider_id = provider_id.strip().lower()
        self._scheme = scheme
        self._host = host
        self._port = port
        self._base_path = base_path
        self._capabilities = capabilities
        self._static_api_key = api_key.strip() if isinstance(api_key, str) else None
        self._api_key_provider = api_key_provider
        self._availability_timeout_seconds = availability_timeout_seconds
        self._inference_timeout_seconds = inference_timeout_seconds
        self._send_response_format = send_response_format
        self._extra_headers: dict[str, str] = dict(extra_headers) if extra_headers else {}
        self._active_connection: http.client.HTTPConnection | None = None
        self._connection_lock = threading.Lock()
        self._cancel_generation = 0

    def __repr__(self) -> str:
        return (
            f"OpenAICompatibleProvider(provider_id={self._provider_id!r}, "
            f"base_url={self.base_url!r}, local={self._capabilities.local_execution!r})"
        )

    @property
    def provider_id(self) -> str:
        return self._provider_id

    @property
    def capabilities(self) -> ProviderCapabilities:
        return self._capabilities

    @property
    def base_url(self) -> str:
        default_port = 443 if self._scheme == "https" else 80
        host_part = self._host if self._port == default_port else f"{self._host}:{self._port}"
        return f"{self._scheme}://{host_part}{self._base_path}"

    def _resolve_api_key(self) -> str | None:
        if self._api_key_provider is not None:
            raw = self._api_key_provider()
            if isinstance(raw, str) and raw.strip():
                return raw.strip()
        if self._static_api_key:
            return self._static_api_key
        if self._capabilities.requires_api_key:
            raise AuthenticationError(
                f"API credentials are missing for provider '{self._provider_id}'.",
                provider_id=self._provider_id,
            )
        return None

    def check_health(self, *, timeout_seconds: float | None = None) -> ProviderHealth:
        started = time.perf_counter()
        timeout = self._availability_timeout_seconds if timeout_seconds is None else timeout_seconds
        if not self._capabilities.model_inventory:
            return ProviderHealth(
                provider_id=self._provider_id,
                available=False,
                error=(
                    f"Provider '{self._provider_id}' does not expose model inventory "
                    "for health checks."
                ),
            )
        try:
            models = self.list_models(timeout_seconds=timeout)
        except AIProviderError as error:
            latency_ms = max(0.0, (time.perf_counter() - started) * 1000.0)
            return ProviderHealth(
                provider_id=self._provider_id,
                available=False,
                error=str(error),
                latency_ms=latency_ms,
            )
        latency_ms = max(0.0, (time.perf_counter() - started) * 1000.0)
        return ProviderHealth(
            provider_id=self._provider_id,
            available=True,
            models=models,
            latency_ms=latency_ms,
        )

    def list_models(self, *, timeout_seconds: float | None = None) -> tuple[ModelInfo, ...]:
        if not self._capabilities.model_inventory:
            raise CapabilityNotSupportedError(
                f"Provider '{self._provider_id}' does not support model inventory.",
                provider_id=self._provider_id,
            )
        timeout = self._availability_timeout_seconds if timeout_seconds is None else timeout_seconds
        payload = self._request_json(
            "GET",
            _join_api_path(self._base_path, "/models"),
            timeout=timeout,
        )
        raw_rows = payload.get("data")
        if not isinstance(raw_rows, list):
            raw_rows = payload.get("models")
        if not isinstance(raw_rows, list):
            raise InvalidResponseError(
                f"Provider '{self._provider_id}' returned an invalid model inventory.",
                provider_id=self._provider_id,
            )
        models: list[ModelInfo] = []
        for row in raw_rows:
            parsed = _parse_model_row(row, local=self._capabilities.local_execution)
            if parsed is not None:
                models.append(parsed)
        return tuple(models)

    def generate(
        self,
        request: AIRequest,
        *,
        request_guard: Callable[[], bool] | None = None,
    ) -> AIResponse:
        if request.response_format == "json" and not self._capabilities.structured_json:
            raise CapabilityNotSupportedError(
                f"Provider '{self._provider_id}' does not support structured JSON generation.",
                provider_id=self._provider_id,
            )
        if request.response_format == "text" and not self._capabilities.text_generation:
            raise CapabilityNotSupportedError(
                f"Provider '{self._provider_id}' does not support text generation.",
                provider_id=self._provider_id,
            )

        started = time.monotonic()
        with self._connection_lock:
            generation = self._cancel_generation

        messages: list[dict[str, str]] = []
        if request.system_prompt:
            messages.append({"role": "system", "content": request.system_prompt})
        messages.append({"role": "user", "content": request.user_prompt})

        payload: dict[str, object] = {
            "model": request.model,
            "messages": messages,
            "temperature": request.temperature,
            "max_tokens": request.max_output_tokens,
            "stream": False,
        }
        use_response_format = (
            request.response_format == "json"
            and self._send_response_format
            and self._capabilities.structured_json
        )
        if use_response_format:
            payload["response_format"] = {"type": "json_object"}

        timeout = (
            request.timeout_seconds
            if request.timeout_seconds > 0
            else self._inference_timeout_seconds
        )
        endpoint = _join_api_path(self._base_path, "/chat/completions")
        try:
            try:
                response = self._request_json(
                    "POST",
                    endpoint,
                    payload,
                    timeout=timeout,
                    request_guard=request_guard,
                    allow_format_fallback=use_response_format,
                )
            except _ResponseFormatRejectedError:
                logger.info(
                    "Provider '%s' rejected response_format=json_object; retrying without it.",
                    self._provider_id,
                )
                fallback_payload = dict(payload)
                fallback_payload.pop("response_format", None)
                response = self._request_json(
                    "POST",
                    endpoint,
                    fallback_payload,
                    timeout=timeout,
                    request_guard=request_guard,
                    allow_format_fallback=False,
                )
        except AIProviderError as error:
            with self._connection_lock:
                cancelled = generation != self._cancel_generation
            if cancelled:
                raise RequestCancelledError(
                    f"Request to '{self._provider_id}' was cancelled.",
                    provider_id=self._provider_id,
                ) from error
            raise

        text = _extract_message_text(response, provider_id=self._provider_id)
        parsed_json = (
            _extract_json_object(text, provider_id=self._provider_id)
            if request.response_format == "json"
            else None
        )
        return AIResponse(
            text=text,
            parsed_json=parsed_json,
            latency_seconds=max(0.0, time.monotonic() - started),
            provider_id=self._provider_id,
            model=request.model,
            usage=_extract_token_usage(response),
        )

    def embed(self, request: EmbeddingRequest) -> EmbeddingResponse:
        if not self._capabilities.embeddings:
            raise CapabilityNotSupportedError(
                f"Provider '{self._provider_id}' does not support embeddings.",
                provider_id=self._provider_id,
            )
        started = time.monotonic()
        payload = {
            "model": request.model,
            "input": list(request.texts),
        }
        response = self._request_json(
            "POST",
            _join_api_path(self._base_path, "/embeddings"),
            payload,
            timeout=request.timeout_seconds,
        )
        raw_data = response.get("data")
        if not isinstance(raw_data, list) or not raw_data:
            raise InvalidResponseError(
                f"Provider '{self._provider_id}' returned invalid embedding data.",
                provider_id=self._provider_id,
            )
        indexed: list[tuple[int, tuple[float, ...]]] = []
        for pos, row in enumerate(raw_data):
            if not isinstance(row, Mapping):
                raise InvalidResponseError(
                    f"Provider '{self._provider_id}' returned an invalid embedding row.",
                    provider_id=self._provider_id,
                )
            vector_raw = row.get("embedding")
            if not isinstance(vector_raw, list) or not vector_raw:
                raise InvalidResponseError(
                    f"Provider '{self._provider_id}' returned an empty embedding vector.",
                    provider_id=self._provider_id,
                )
            try:
                vector = tuple(float(value) for value in vector_raw)
            except (TypeError, ValueError) as error:
                raise InvalidResponseError(
                    f"Provider '{self._provider_id}' embedding vector must contain numbers.",
                    provider_id=self._provider_id,
                ) from error
            index_raw = row.get("index", pos)
            index = (
                index_raw if isinstance(index_raw, int) and not isinstance(index_raw, bool) else pos
            )
            indexed.append((index, vector))
        indexed.sort(key=lambda item: item[0])
        vectors = tuple(vector for _, vector in indexed)
        return EmbeddingResponse(
            vectors=vectors,
            dimensions=len(vectors[0]),
            provider_id=self._provider_id,
            model=request.model,
            latency_seconds=max(0.0, time.monotonic() - started),
            usage=_extract_token_usage(response),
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
        allow_format_fallback: bool = False,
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
                    f"Request to '{self._provider_id}' was cancelled.",
                    provider_id=self._provider_id,
                )
            headers = {
                "Accept": "application/json",
                "User-Agent": _USER_AGENT,
            }
            if self._extra_headers:
                headers.update(self._extra_headers)
            if api_key:
                headers["Authorization"] = f"Bearer {api_key}"
            if body is not None:
                headers["Content-Type"] = "application/json"
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            status = response.status
            if status in (401, 403):
                hint = (
                    " Check your API key and model permissions."
                    if status == 403
                    else " Verify your API key in Settings."
                )
                raise AuthenticationError(
                    f"Authentication failed for provider '{self._provider_id}' (HTTP {status})."
                    + hint,
                    provider_id=self._provider_id,
                )
            if status == 404:
                raise ModelNotFoundError(
                    f"Resource or model not found on '{self._provider_id}' (HTTP 404). "
                    "Verify the model identifier and endpoint URL.",
                    provider_id=self._provider_id,
                )
            if status == 429:
                retry_after = _parse_retry_after(response.getheader("Retry-After"))
                raise RateLimitError(
                    f"Rate limit exceeded for provider '{self._provider_id}' (HTTP 429). "
                    "Retrying shortly.",
                    provider_id=self._provider_id,
                    retry_after_seconds=retry_after,
                )
            if status in (400, 422):
                if allow_format_fallback:
                    raise _ResponseFormatRejectedError(
                        f"Provider '{self._provider_id}' rejected request format (HTTP {status}).",
                        provider_id=self._provider_id,
                    )
                raise InvalidResponseError(
                    f"Provider '{self._provider_id}' rejected the request (HTTP {status}).",
                    provider_id=self._provider_id,
                )
            if status < 200 or status >= 300:
                raise ProviderUnavailableError(
                    f"Provider '{self._provider_id}' request failed with HTTP {status}.",
                    provider_id=self._provider_id,
                )
            response_body = response.read(_RESPONSE_LIMIT_BYTES + 1)
            if len(response_body) > _RESPONSE_LIMIT_BYTES:
                raise InvalidResponseError(
                    f"Provider '{self._provider_id}' response exceeded the size limit.",
                    provider_id=self._provider_id,
                )
            try:
                decoded = json.loads(response_body)
            except json.JSONDecodeError as error:
                raise InvalidResponseError(
                    f"Provider '{self._provider_id}' returned malformed JSON.",
                    provider_id=self._provider_id,
                ) from error
            if not isinstance(decoded, dict):
                raise InvalidResponseError(
                    f"Provider '{self._provider_id}' response must be a JSON object.",
                    provider_id=self._provider_id,
                )
            return decoded
        except TimeoutError as error:
            raise RequestTimeoutError(
                f"Provider '{self._provider_id}' request failed: {type(error).__name__}.",
                provider_id=self._provider_id,
            ) from error
        except (OSError, http.client.HTTPException) as error:
            raise ProviderUnavailableError(
                f"Provider '{self._provider_id}' request failed: {type(error).__name__}.",
                provider_id=self._provider_id,
            ) from error
        finally:
            with self._connection_lock:
                if self._active_connection is connection:
                    self._active_connection = None
            connection.close()


def create_openai_provider(
    *,
    base_url: str = DEFAULT_OPENAI_BASE_URL,
    api_key: str | None = None,
    api_key_provider: Callable[[], str | None] | None = None,
    availability_timeout_seconds: float = 10.0,
    inference_timeout_seconds: float = 45.0,
) -> OpenAICompatibleProvider:
    """Create the OpenAI cloud API provider."""
    return OpenAICompatibleProvider(
        "openai",
        base_url,
        ProviderCapabilities(
            text_generation=True,
            structured_json=True,
            embeddings=True,
            model_inventory=True,
            model_delete=False,
            local_execution=False,
            requires_api_key=True,
        ),
        api_key=api_key,
        api_key_provider=api_key_provider,
        availability_timeout_seconds=availability_timeout_seconds,
        inference_timeout_seconds=inference_timeout_seconds,
    )


def create_nvidia_provider(
    *,
    base_url: str = DEFAULT_NVIDIA_BASE_URL,
    api_key: str | None = None,
    api_key_provider: Callable[[], str | None] | None = None,
    availability_timeout_seconds: float = 10.0,
    inference_timeout_seconds: float = 45.0,
) -> OpenAICompatibleProvider:
    """Create the NVIDIA NIM OpenAI-compatible cloud provider."""
    return OpenAICompatibleProvider(
        "nvidia",
        base_url,
        ProviderCapabilities(
            text_generation=True,
            structured_json=True,
            embeddings=True,
            model_inventory=True,
            model_delete=False,
            local_execution=False,
            requires_api_key=True,
        ),
        api_key=api_key,
        api_key_provider=api_key_provider,
        availability_timeout_seconds=availability_timeout_seconds,
        inference_timeout_seconds=inference_timeout_seconds,
    )


def create_groq_provider(
    *,
    base_url: str = DEFAULT_GROQ_BASE_URL,
    api_key: str | None = None,
    api_key_provider: Callable[[], str | None] | None = None,
    availability_timeout_seconds: float = 10.0,
    inference_timeout_seconds: float = 45.0,
) -> OpenAICompatibleProvider:
    """Create the Groq OpenAI-compatible cloud provider (offers a free tier)."""
    return OpenAICompatibleProvider(
        "groq",
        base_url,
        ProviderCapabilities(
            text_generation=True,
            structured_json=True,
            embeddings=False,
            model_inventory=True,
            model_delete=False,
            local_execution=False,
            requires_api_key=True,
        ),
        api_key=api_key,
        api_key_provider=api_key_provider,
        availability_timeout_seconds=availability_timeout_seconds,
        inference_timeout_seconds=inference_timeout_seconds,
    )


def create_openrouter_provider(
    *,
    base_url: str = DEFAULT_OPENROUTER_BASE_URL,
    api_key: str | None = None,
    api_key_provider: Callable[[], str | None] | None = None,
    availability_timeout_seconds: float = 10.0,
    inference_timeout_seconds: float = 45.0,
) -> OpenAICompatibleProvider:
    """Create the OpenRouter OpenAI-compatible cloud provider (offers free models)."""
    return OpenAICompatibleProvider(
        "openrouter",
        base_url,
        ProviderCapabilities(
            text_generation=True,
            structured_json=True,
            embeddings=False,
            model_inventory=True,
            model_delete=False,
            local_execution=False,
            requires_api_key=True,
        ),
        api_key=api_key,
        api_key_provider=api_key_provider,
        availability_timeout_seconds=availability_timeout_seconds,
        inference_timeout_seconds=inference_timeout_seconds,
        extra_headers={"X-Title": "PAWS AI"},
    )


def create_lmstudio_provider(
    *,
    base_url: str = DEFAULT_LMSTUDIO_BASE_URL,
    api_key: str | None = None,
    api_key_provider: Callable[[], str | None] | None = None,
    availability_timeout_seconds: float = 2.0,
    inference_timeout_seconds: float = 45.0,
) -> OpenAICompatibleProvider:
    """Create a local LM Studio OpenAI-compatible provider."""
    return OpenAICompatibleProvider(
        "lmstudio",
        base_url,
        ProviderCapabilities(
            text_generation=True,
            structured_json=True,
            embeddings=True,
            model_inventory=True,
            model_delete=False,
            local_execution=True,
            requires_api_key=False,
        ),
        api_key=api_key,
        api_key_provider=api_key_provider,
        availability_timeout_seconds=availability_timeout_seconds,
        inference_timeout_seconds=inference_timeout_seconds,
    )


def create_llamacpp_provider(
    *,
    base_url: str = DEFAULT_LLAMACPP_BASE_URL,
    api_key: str | None = None,
    api_key_provider: Callable[[], str | None] | None = None,
    availability_timeout_seconds: float = 2.0,
    inference_timeout_seconds: float = 45.0,
) -> OpenAICompatibleProvider:
    """Create a local llama.cpp server OpenAI-compatible provider."""
    return OpenAICompatibleProvider(
        "llamacpp",
        base_url,
        ProviderCapabilities(
            text_generation=True,
            structured_json=True,
            embeddings=False,
            model_inventory=True,
            model_delete=False,
            local_execution=True,
            requires_api_key=False,
        ),
        api_key=api_key,
        api_key_provider=api_key_provider,
        availability_timeout_seconds=availability_timeout_seconds,
        inference_timeout_seconds=inference_timeout_seconds,
    )


def create_custom_openai_provider(
    *,
    provider_id: str = "custom",
    base_url: str = DEFAULT_CUSTOM_OPENAI_BASE_URL,
    local_execution: bool = True,
    requires_api_key: bool = False,
    api_key: str | None = None,
    api_key_provider: Callable[[], str | None] | None = None,
    capabilities: ProviderCapabilities | None = None,
    availability_timeout_seconds: float = 3.0,
    inference_timeout_seconds: float = 45.0,
    send_response_format: bool = True,
) -> OpenAICompatibleProvider:
    """Create a configurable custom OpenAI-compatible provider."""
    resolved_caps = capabilities or ProviderCapabilities(
        text_generation=True,
        structured_json=True,
        embeddings=False,
        model_inventory=True,
        model_delete=False,
        local_execution=local_execution,
        requires_api_key=requires_api_key,
    )
    return OpenAICompatibleProvider(
        provider_id,
        base_url,
        resolved_caps,
        api_key=api_key,
        api_key_provider=api_key_provider,
        availability_timeout_seconds=availability_timeout_seconds,
        inference_timeout_seconds=inference_timeout_seconds,
        send_response_format=send_response_format,
    )


__all__ = [
    "DEFAULT_CUSTOM_OPENAI_BASE_URL",
    "DEFAULT_GROQ_BASE_URL",
    "DEFAULT_LLAMACPP_BASE_URL",
    "DEFAULT_LMSTUDIO_BASE_URL",
    "DEFAULT_NVIDIA_BASE_URL",
    "DEFAULT_OPENAI_BASE_URL",
    "DEFAULT_OPENROUTER_BASE_URL",
    "OpenAICompatibleProvider",
    "create_custom_openai_provider",
    "create_groq_provider",
    "create_llamacpp_provider",
    "create_lmstudio_provider",
    "create_nvidia_provider",
    "create_openai_provider",
    "create_openrouter_provider",
    "is_local_endpoint_url",
]
