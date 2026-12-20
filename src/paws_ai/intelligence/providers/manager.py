"""AI provider manager enforcing privacy gates, capabilities, resources, and routing."""

from __future__ import annotations

import hashlib
import json
import logging
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace

from paws_ai.core.credentials import (
    CredentialStore,
    CredentialStoreError,
    default_credential_store,
)
from paws_ai.intelligence.providers.base import (
    AIProvider,
    AIProviderError,
    AIRequest,
    AIResponse,
    AuthenticationError,
    CapabilityNotSupportedError,
    EmbeddingRequest,
    EmbeddingResponse,
    InsufficientResourceError,
    InvalidResponseError,
    ModelInfo,
    ModelNotFoundError,
    PrivacyPolicyError,
    ProviderHealth,
    ProviderUnavailableError,
    RateLimitError,
    RequestCancelledError,
    RequestTimeoutError,
    is_ai_provider,
)
from paws_ai.intelligence.providers.reliability import (
    RETRYABLE_ERRORS,
    ProviderReliabilityTracker,
    ProviderRuntimeState,
    retry_with_backoff,
)
from paws_ai.intelligence.providers.resources import (
    HardwareSnapshot,
    assess_local_model_suitability,
    detect_hardware,
)

logger = logging.getLogger(__name__)

_FALLBACK_ELIGIBLE_ERRORS = (
    ProviderUnavailableError,
    RequestTimeoutError,
    InsufficientResourceError,
    ModelNotFoundError,
    RateLimitError,
)


@dataclass(frozen=True)
class ProviderPolicy:
    """Routing and privacy policy enforced by ``AIProviderManager``."""

    local_only_mode: bool = True
    cloud_consent_granted: bool = False
    primary_provider_id: str = "ollama"
    primary_model: str = "qwen3:8b"
    fallback_provider_id: str | None = None
    fallback_model: str = ""
    allow_local_to_cloud_fallback: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.local_only_mode, bool):
            raise ValueError("local_only_mode must be a bool.")
        if not isinstance(self.cloud_consent_granted, bool):
            raise ValueError("cloud_consent_granted must be a bool.")
        if not isinstance(self.allow_local_to_cloud_fallback, bool):
            raise ValueError("allow_local_to_cloud_fallback must be a bool.")
        if not isinstance(self.primary_provider_id, str) or not self.primary_provider_id.strip():
            raise ValueError("primary_provider_id must be a non-empty string.")
        if self.fallback_provider_id is not None and not self.fallback_provider_id.strip():
            raise ValueError("fallback_provider_id must be None or a non-empty string.")


class AIProviderManager:
    """Central registry and privacy-enforcing router for AI providers."""

    def __init__(
        self,
        policy: ProviderPolicy | None = None,
        *,
        credential_store: CredentialStore | None = None,
        hardware_probe: Callable[[], HardwareSnapshot] = detect_hardware,
        providers: Iterable[AIProvider] = (),
        reliability: ProviderReliabilityTracker | None = None,
        max_retries: int = 2,
        retry_base_delay_seconds: float = 0.25,
    ) -> None:
        self._lock = threading.RLock()
        self._policy = policy or ProviderPolicy()
        self._credential_store = credential_store or default_credential_store()
        self._hardware_probe = hardware_probe
        self._reliability = reliability or ProviderReliabilityTracker()
        self._max_retries = max(0, max_retries)
        self._retry_base_delay_seconds = max(0.0, retry_base_delay_seconds)
        self._inflight: dict[str, threading.Event] = {}
        self._inflight_results: dict[str, AIResponse | BaseException] = {}
        self._providers: dict[str, AIProvider] = {}
        self._cached_models: dict[str, tuple[ModelInfo, ...]] = {}
        for provider in providers:
            self.register(provider)

    @property
    def reliability(self) -> ProviderReliabilityTracker:
        return self._reliability

    def reliability_state(self, provider_id: str) -> ProviderRuntimeState:
        return self._reliability.state(provider_id)

    def all_reliability_states(self) -> dict[str, ProviderRuntimeState]:
        return self._reliability.all_states()

    @property
    def policy(self) -> ProviderPolicy:
        with self._lock:
            return self._policy

    def update_policy(self, policy: ProviderPolicy) -> None:
        with self._lock:
            self._policy = policy

    def register(self, provider: AIProvider) -> None:
        if not is_ai_provider(provider):
            raise TypeError("Provider must implement the AIProvider protocol.")
        provider_id = provider.provider_id
        if not isinstance(provider_id, str) or not provider_id.strip():
            raise ValueError("Provider.provider_id must be a non-empty string.")
        key = provider_id.strip().lower()
        with self._lock:
            self._providers[key] = provider

    def unregister(self, provider_id: str) -> None:
        key = provider_id.strip().lower()
        with self._lock:
            self._providers.pop(key, None)
            self._cached_models.pop(key, None)

    def get_provider(self, provider_id: str) -> AIProvider | None:
        key = provider_id.strip().lower()
        with self._lock:
            return self._providers.get(key)

    def list_providers(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(sorted(self._providers))

    def validate_provider_access(
        self,
        provider_id: str,
        *,
        is_fallback_from_local: bool = False,
    ) -> AIProvider:
        """Enforce registration, privacy policy, and credential presence."""
        target_id = provider_id.strip().lower()
        with self._lock:
            policy = self._policy
            provider = self._providers.get(target_id)
        if provider is None:
            raise ProviderUnavailableError(
                f"Provider '{target_id}' is not registered.",
                provider_id=target_id,
            )
        caps = provider.capabilities
        if not caps.local_execution:
            if policy.local_only_mode:
                raise PrivacyPolicyError(
                    f"Cloud provider '{target_id}' blocked because local-only mode is enabled.",
                    provider_id=target_id,
                )
            if not policy.cloud_consent_granted:
                raise PrivacyPolicyError(
                    f"Cloud provider '{target_id}' blocked until explicit cloud consent is "
                    "granted.",
                    provider_id=target_id,
                )
            if is_fallback_from_local and not policy.allow_local_to_cloud_fallback:
                raise PrivacyPolicyError(
                    f"Silent local-to-cloud fallback to '{target_id}' is blocked by privacy "
                    "policy.",
                    provider_id=target_id,
                )
        if caps.requires_api_key:
            try:
                secret = self._credential_store.get(target_id)
            except CredentialStoreError as error:
                raise AuthenticationError(
                    f"Could not read API credentials for provider '{target_id}'.",
                    provider_id=target_id,
                ) from error
            if not secret:
                raise AuthenticationError(
                    f"API credentials are missing for provider '{target_id}'.",
                    provider_id=target_id,
                )
        return provider

    def check_health(
        self,
        provider_id: str | None = None,
        *,
        timeout_seconds: float = 3.0,
    ) -> ProviderHealth:
        """Check provider health without making outbound calls when blocked by policy."""
        target_id = (
            (self.policy.primary_provider_id if provider_id is None else provider_id)
            .strip()
            .lower()
        )
        try:
            provider = self.validate_provider_access(target_id)
        except AIProviderError as error:
            return ProviderHealth(
                provider_id=target_id,
                available=False,
                error=str(error),
            )
        try:
            health = provider.check_health(timeout_seconds=timeout_seconds)
        except AIProviderError as error:
            return ProviderHealth(
                provider_id=target_id,
                available=False,
                error=str(error),
            )
        if health.available and health.models:
            with self._lock:
                self._cached_models[target_id] = health.models
        self._reliability.record_health(
            target_id,
            connected=health.available,
            model_available=bool(health.models),
            error=health.error,
        )
        return health

    def generate(
        self,
        request: AIRequest,
        *,
        provider_id: str | None = None,
        request_guard: Callable[[], bool] | None = None,
        check_resources: bool = True,
        model_info: ModelInfo | None = None,
    ) -> AIResponse:
        """Route a generation request with privacy, capability, resource, and fallback checks."""
        with self._lock:
            policy = self._policy
        explicit_target = provider_id is not None
        target_id = (
            (policy.primary_provider_id if provider_id is None else provider_id).strip().lower()
        )

        try:
            return self._dispatch_generate(
                target_id,
                request,
                request_guard=request_guard,
                check_resources=check_resources,
                model_info=model_info,
                is_fallback_from_local=False,
            )
        except (RequestCancelledError, PrivacyPolicyError):
            raise
        except _FALLBACK_ELIGIBLE_ERRORS as primary_error:
            fallback_id = policy.fallback_provider_id
            if explicit_target or not fallback_id:
                raise
            normalized_fallback = fallback_id.strip().lower()
            if normalized_fallback == target_id:
                raise
            primary_provider = self.get_provider(target_id)
            primary_is_local = (
                primary_provider.capabilities.local_execution
                if primary_provider is not None
                else True
            )
            fallback_model = policy.fallback_model.strip() or request.model
            fallback_request = replace(request, model=fallback_model)
            try:
                self.validate_provider_access(
                    normalized_fallback,
                    is_fallback_from_local=primary_is_local,
                )
            except PrivacyPolicyError as policy_error:
                logger.warning(
                    "Fallback from '%s' to '%s' blocked by privacy policy: %s",
                    target_id,
                    normalized_fallback,
                    policy_error,
                )
                raise primary_error from None
            return self._dispatch_generate(
                normalized_fallback,
                fallback_request,
                request_guard=request_guard,
                check_resources=check_resources,
                model_info=None,
                is_fallback_from_local=primary_is_local,
            )

    def _dispatch_generate(
        self,
        target_id: str,
        request: AIRequest,
        *,
        request_guard: Callable[[], bool] | None,
        check_resources: bool,
        model_info: ModelInfo | None,
        is_fallback_from_local: bool,
    ) -> AIResponse:
        provider = self.validate_provider_access(
            target_id,
            is_fallback_from_local=is_fallback_from_local,
        )
        caps = provider.capabilities
        if request.response_format == "json" and not caps.structured_json:
            raise CapabilityNotSupportedError(
                f"Provider '{target_id}' does not support structured JSON generation.",
                provider_id=target_id,
            )
        if request.response_format == "text" and not caps.text_generation:
            raise CapabilityNotSupportedError(
                f"Provider '{target_id}' does not support text generation.",
                provider_id=target_id,
            )
        if caps.local_execution and check_resources:
            resolved_model = self._resolve_model_info(
                target_id,
                provider,
                request.model,
                supplied=model_info,
            )
            suitability = assess_local_model_suitability(
                resolved_model,
                self._hardware_probe(),
                num_ctx=request.num_ctx,
            )
            if not suitability.eligible:
                raise InsufficientResourceError(
                    suitability.reason,
                    provider_id=target_id,
                )

        allowed, breaker_reason = self._reliability.allow_request(target_id)
        if not allowed:
            raise ProviderUnavailableError(breaker_reason, provider_id=target_id)

        dedup_key = hashlib.sha256(
            "\0".join(
                (target_id, request.model, request.system_prompt, request.user_prompt)
            ).encode("utf-8")
        ).hexdigest()
        is_owner = False
        wait_event: threading.Event | None = None
        with self._lock:
            existing = self._inflight.get(dedup_key)
            if existing is not None:
                wait_event = existing
            else:
                wait_event = threading.Event()
                self._inflight[dedup_key] = wait_event
                is_owner = True

        if not is_owner:
            wait_event.wait(timeout=max(1.0, request.timeout_seconds))
            with self._lock:
                outcome = self._inflight_results.get(dedup_key)
            if isinstance(outcome, AIResponse):
                return outcome
            if isinstance(outcome, BaseException):
                raise outcome
            raise ProviderUnavailableError(
                f"Duplicate request to '{target_id}' did not produce a result.",
                provider_id=target_id,
            )

        def _invoke() -> AIResponse:
            resp = provider.generate(request, request_guard=request_guard)
            if request.response_format == "json":
                parsed = resp.parsed_json
                if parsed is None:
                    try:
                        decoded = json.loads(resp.text)
                    except (json.JSONDecodeError, TypeError) as error:
                        raise InvalidResponseError(
                            f"Provider '{target_id}' returned malformed JSON.",
                            provider_id=target_id,
                        ) from error
                    if not isinstance(decoded, dict):
                        raise InvalidResponseError(
                            f"Provider '{target_id}' JSON response must be an object.",
                            provider_id=target_id,
                        )
                    resp = replace(resp, parsed_json=decoded)
            return resp

        try:
            response = retry_with_backoff(
                _invoke,
                max_retries=self._max_retries,
                base_delay_seconds=self._retry_base_delay_seconds,
                cancel_check=(None if request_guard is None else lambda: not request_guard()),
            )
        except BaseException as error:
            if isinstance(error, AIProviderError) and not isinstance(error, RequestCancelledError):
                self._reliability.record_failure(
                    target_id,
                    reason=str(error),
                    transient=isinstance(error, RETRYABLE_ERRORS),
                    model_name=request.model,
                )
            with self._lock:
                self._inflight_results[dedup_key] = error
                self._inflight.pop(dedup_key, None)
                wait_event.set()
            raise
        else:
            self._reliability.record_success(target_id, model_name=request.model)
            with self._lock:
                self._inflight_results[dedup_key] = response
                self._inflight.pop(dedup_key, None)
                wait_event.set()
            return response

    def _resolve_model_info(
        self,
        target_id: str,
        provider: AIProvider,
        model_name: str,
        *,
        supplied: ModelInfo | None,
    ) -> ModelInfo:
        if supplied is not None:
            return supplied
        with self._lock:
            cached = self._cached_models.get(target_id, ())
        match = next((item for item in cached if item.name == model_name), None)
        if match is not None:
            return match
        if provider.capabilities.model_inventory:
            models = provider.list_models()
            with self._lock:
                self._cached_models[target_id] = models
            match = next((item for item in models if item.name == model_name), None)
            if match is None:
                raise ModelNotFoundError(
                    f"Model '{model_name}' is not installed on provider '{target_id}'.",
                    provider_id=target_id,
                )
            return match
        return ModelInfo(name=model_name, size_bytes=None, local=True)

    def embed(
        self,
        request: EmbeddingRequest,
        *,
        provider_id: str | None = None,
    ) -> EmbeddingResponse:
        """Route an embedding request after enforcing privacy and capability checks."""
        target_id = (
            (self.policy.primary_provider_id if provider_id is None else provider_id)
            .strip()
            .lower()
        )
        provider = self.validate_provider_access(target_id)
        if not provider.capabilities.embeddings:
            raise CapabilityNotSupportedError(
                f"Provider '{target_id}' does not support embeddings.",
                provider_id=target_id,
            )
        return provider.embed(request)

    def cancel_current_request(self, provider_id: str | None = None) -> None:
        """Cancel in-flight work on one provider or all registered providers."""
        with self._lock:
            if provider_id is None:
                targets = tuple(self._providers.values())
            else:
                target = self._providers.get(provider_id.strip().lower())
                targets = (target,) if target is not None else ()
        for provider in targets:
            provider.cancel_current_request()
