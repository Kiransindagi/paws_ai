"""Provider configuration registry, manager builder, and connection diagnostics."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from paws_ai.core.credentials import CredentialStore, default_credential_store
from paws_ai.intelligence.providers.base import (
    AIProvider,
    AuthenticationError,
    ModelInfo,
    PrivacyPolicyError,
    ProviderCapabilities,
    ProviderUnavailableError,
)
from paws_ai.intelligence.providers.gemini import DEFAULT_GEMINI_BASE_URL, GeminiProvider
from paws_ai.intelligence.providers.manager import AIProviderManager
from paws_ai.intelligence.providers.ollama import OllamaProvider
from paws_ai.intelligence.providers.openai_compat import (
    DEFAULT_CUSTOM_OPENAI_BASE_URL,
    DEFAULT_GROQ_BASE_URL,
    DEFAULT_LLAMACPP_BASE_URL,
    DEFAULT_LMSTUDIO_BASE_URL,
    DEFAULT_NVIDIA_BASE_URL,
    DEFAULT_OPENAI_BASE_URL,
    DEFAULT_OPENROUTER_BASE_URL,
    create_custom_openai_provider,
    create_groq_provider,
    create_llamacpp_provider,
    create_lmstudio_provider,
    create_nvidia_provider,
    create_openai_provider,
    create_openrouter_provider,
    is_local_endpoint_url,
)
from paws_ai.intelligence.providers.resources import (
    HardwareSnapshot,
    assess_local_model_suitability,
    detect_hardware,
)

if TYPE_CHECKING:
    from paws_ai.intelligence.settings import LocalAISettings

ProviderType = Literal[
    "ollama",
    "lmstudio",
    "llamacpp",
    "custom",
    "openai",
    "gemini",
    "groq",
    "openrouter",
    "nvidia",
]

ConnectionStatusCode = Literal[
    "connected",
    "unavailable",
    "auth_failed",
    "model_unavailable",
    "insufficient_resources",
    "cloud_blocked",
    "no_provider",
]


@dataclass(frozen=True)
class ProviderConfig:
    """Non-secret descriptor for a configured AI provider."""

    provider_id: str
    provider_type: ProviderType
    display_name: str
    base_url: str = ""
    default_model: str = ""
    credential_ref: str = ""
    enabled: bool = True
    local: bool = True
    capabilities: ProviderCapabilities = ProviderCapabilities()


@dataclass(frozen=True)
class ProviderStatusReport:
    """Normalized human-readable connection & readiness report for UI display."""

    provider_id: str
    status: ConnectionStatusCode
    headline: str
    detail: str
    models: tuple[ModelInfo, ...] = ()
    latency_ms: float | None = None


BUILTIN_PROVIDER_CONFIGS: dict[str, ProviderConfig] = {
    "ollama": ProviderConfig(
        provider_id="ollama",
        provider_type="ollama",
        display_name="Ollama (Local)",
        base_url="http://127.0.0.1:11434",
        default_model="qwen3:8b",
        enabled=True,
        local=True,
        capabilities=ProviderCapabilities(
            text_generation=True,
            structured_json=True,
            embeddings=True,
            model_inventory=True,
            model_delete=True,
            local_execution=True,
            requires_api_key=False,
        ),
    ),
    "lmstudio": ProviderConfig(
        provider_id="lmstudio",
        provider_type="lmstudio",
        display_name="LM Studio (Local)",
        base_url=DEFAULT_LMSTUDIO_BASE_URL,
        default_model="",
        enabled=True,
        local=True,
        capabilities=ProviderCapabilities(
            text_generation=True,
            structured_json=True,
            embeddings=True,
            model_inventory=True,
            model_delete=False,
            local_execution=True,
            requires_api_key=False,
        ),
    ),
    "llamacpp": ProviderConfig(
        provider_id="llamacpp",
        provider_type="llamacpp",
        display_name="llama.cpp Server (Local)",
        base_url=DEFAULT_LLAMACPP_BASE_URL,
        default_model="",
        enabled=True,
        local=True,
        capabilities=ProviderCapabilities(
            text_generation=True,
            structured_json=True,
            embeddings=False,
            model_inventory=True,
            model_delete=False,
            local_execution=True,
            requires_api_key=False,
        ),
    ),
    "custom": ProviderConfig(
        provider_id="custom",
        provider_type="custom",
        display_name="Custom OpenAI-Compatible",
        base_url=DEFAULT_CUSTOM_OPENAI_BASE_URL,
        default_model="",
        credential_ref="custom",
        enabled=True,
        local=True,
        capabilities=ProviderCapabilities(
            text_generation=True,
            structured_json=True,
            embeddings=False,
            model_inventory=True,
            model_delete=False,
            local_execution=True,
            requires_api_key=False,
        ),
    ),
    "openai": ProviderConfig(
        provider_id="openai",
        provider_type="openai",
        display_name="OpenAI (Cloud)",
        base_url=DEFAULT_OPENAI_BASE_URL,
        default_model="gpt-4o-mini",
        credential_ref="openai",
        enabled=True,
        local=False,
        capabilities=ProviderCapabilities(
            text_generation=True,
            structured_json=True,
            embeddings=True,
            model_inventory=True,
            model_delete=False,
            local_execution=False,
            requires_api_key=True,
        ),
    ),
    "gemini": ProviderConfig(
        provider_id="gemini",
        provider_type="gemini",
        display_name="Google Gemini (Free Tier / Cloud)",
        base_url=DEFAULT_GEMINI_BASE_URL,
        default_model="gemini-2.5-flash",
        credential_ref="gemini",
        enabled=True,
        local=False,
        capabilities=ProviderCapabilities(
            text_generation=True,
            structured_json=True,
            embeddings=True,
            model_inventory=True,
            model_delete=False,
            local_execution=False,
            requires_api_key=True,
        ),
    ),
    "groq": ProviderConfig(
        provider_id="groq",
        provider_type="groq",
        display_name="Groq (Free Tier / Cloud)",
        base_url=DEFAULT_GROQ_BASE_URL,
        default_model="llama-3.1-8b-instant",
        credential_ref="groq",
        enabled=True,
        local=False,
        capabilities=ProviderCapabilities(
            text_generation=True,
            structured_json=True,
            embeddings=False,
            model_inventory=True,
            model_delete=False,
            local_execution=False,
            requires_api_key=True,
        ),
    ),
    "openrouter": ProviderConfig(
        provider_id="openrouter",
        provider_type="openrouter",
        display_name="OpenRouter (Free Tier / Cloud)",
        base_url=DEFAULT_OPENROUTER_BASE_URL,
        default_model="meta-llama/llama-3.3-70b-instruct:free",
        credential_ref="openrouter",
        enabled=True,
        local=False,
        capabilities=ProviderCapabilities(
            text_generation=True,
            structured_json=True,
            embeddings=False,
            model_inventory=True,
            model_delete=False,
            local_execution=False,
            requires_api_key=True,
        ),
    ),
    "nvidia": ProviderConfig(
        provider_id="nvidia",
        provider_type="nvidia",
        display_name="NVIDIA NIM (Free Tier / Cloud)",
        base_url=DEFAULT_NVIDIA_BASE_URL,
        default_model="meta/llama-3.3-70b-instruct",
        credential_ref="nvidia",
        enabled=True,
        local=False,
        capabilities=ProviderCapabilities(
            text_generation=True,
            structured_json=True,
            embeddings=True,
            model_inventory=True,
            model_delete=False,
            local_execution=False,
            requires_api_key=True,
        ),
    ),
}


def _safe_key_reader(
    credential_store: CredentialStore,
    credential_ref: str,
) -> Callable[[], str | None]:
    def _read() -> str | None:
        return credential_store.get(credential_ref)

    return _read


def create_provider_from_config(
    config: ProviderConfig,
    *,
    credential_store: CredentialStore | None = None,
    availability_timeout_seconds: float = 3.0,
    inference_timeout_seconds: float = 45.0,
) -> AIProvider:
    """Instantiate the matching ``AIProvider`` adapter for ``config``."""
    store = credential_store or default_credential_store()
    ref = config.credential_ref or config.provider_id
    key_reader = _safe_key_reader(store, ref)

    if config.provider_type == "ollama":
        return OllamaProvider(
            availability_timeout_seconds=min(availability_timeout_seconds, 2.0),
            inference_timeout_seconds=inference_timeout_seconds,
            base_url=config.base_url or "http://127.0.0.1:11434",
        )
    cloud_timeout = max(availability_timeout_seconds, 10.0)
    if config.provider_type == "openai":
        return create_openai_provider(
            base_url=config.base_url or DEFAULT_OPENAI_BASE_URL,
            api_key_provider=key_reader,
            availability_timeout_seconds=cloud_timeout,
            inference_timeout_seconds=inference_timeout_seconds,
        )
    if config.provider_type == "groq":
        return create_groq_provider(
            base_url=config.base_url or DEFAULT_GROQ_BASE_URL,
            api_key_provider=key_reader,
            availability_timeout_seconds=cloud_timeout,
            inference_timeout_seconds=inference_timeout_seconds,
        )
    if config.provider_type == "openrouter":
        return create_openrouter_provider(
            base_url=config.base_url or DEFAULT_OPENROUTER_BASE_URL,
            api_key_provider=key_reader,
            availability_timeout_seconds=cloud_timeout,
            inference_timeout_seconds=inference_timeout_seconds,
        )
    if config.provider_type == "nvidia":
        return create_nvidia_provider(
            base_url=config.base_url or DEFAULT_NVIDIA_BASE_URL,
            api_key_provider=key_reader,
            availability_timeout_seconds=cloud_timeout,
            inference_timeout_seconds=inference_timeout_seconds,
        )
    if config.provider_type == "gemini":
        return GeminiProvider(
            base_url=config.base_url or DEFAULT_GEMINI_BASE_URL,
            api_key_provider=key_reader,
            availability_timeout_seconds=cloud_timeout,
            inference_timeout_seconds=inference_timeout_seconds,
        )
    if config.provider_type == "lmstudio":
        return create_lmstudio_provider(
            base_url=config.base_url or DEFAULT_LMSTUDIO_BASE_URL,
            api_key_provider=key_reader,
            availability_timeout_seconds=min(availability_timeout_seconds, 2.0),
            inference_timeout_seconds=inference_timeout_seconds,
        )
    if config.provider_type == "llamacpp":
        return create_llamacpp_provider(
            base_url=config.base_url or DEFAULT_LLAMACPP_BASE_URL,
            api_key_provider=key_reader,
            availability_timeout_seconds=min(availability_timeout_seconds, 2.0),
            inference_timeout_seconds=inference_timeout_seconds,
        )
    return create_custom_openai_provider(
        provider_id=config.provider_id,
        base_url=config.base_url or DEFAULT_CUSTOM_OPENAI_BASE_URL,
        local_execution=config.local,
        requires_api_key=config.capabilities.requires_api_key,
        api_key_provider=key_reader,
        capabilities=config.capabilities,
        availability_timeout_seconds=availability_timeout_seconds,
        inference_timeout_seconds=inference_timeout_seconds,
    )


def register_builtin_providers(
    manager: AIProviderManager,
    settings: LocalAISettings,
    *,
    credential_store: CredentialStore | None = None,
    ollama_provider: OllamaProvider | None = None,
) -> None:
    """Register or refresh all built-in local and cloud providers on ``manager``."""
    store = credential_store or default_credential_store()
    configs = (
        ProviderConfig(
            **{
                **BUILTIN_PROVIDER_CONFIGS["ollama"].__dict__,
                "base_url": settings.ollama_base_url,
            }
        ),
        ProviderConfig(
            **{
                **BUILTIN_PROVIDER_CONFIGS["lmstudio"].__dict__,
                "base_url": settings.lmstudio_base_url,
            }
        ),
        ProviderConfig(
            **{
                **BUILTIN_PROVIDER_CONFIGS["llamacpp"].__dict__,
                "base_url": settings.llamacpp_base_url,
            }
        ),
        ProviderConfig(
            **{
                **BUILTIN_PROVIDER_CONFIGS["custom"].__dict__,
                "base_url": settings.custom_base_url,
                "local": settings.custom_local_execution
                and is_local_endpoint_url(settings.custom_base_url),
                "capabilities": ProviderCapabilities(
                    text_generation=True,
                    structured_json=True,
                    embeddings=False,
                    model_inventory=True,
                    model_delete=False,
                    local_execution=settings.custom_local_execution
                    and is_local_endpoint_url(settings.custom_base_url),
                    requires_api_key=not (
                        settings.custom_local_execution
                        and is_local_endpoint_url(settings.custom_base_url)
                    ),
                ),
            }
        ),
        BUILTIN_PROVIDER_CONFIGS["openai"],
        BUILTIN_PROVIDER_CONFIGS["gemini"],
        BUILTIN_PROVIDER_CONFIGS["groq"],
        BUILTIN_PROVIDER_CONFIGS["openrouter"],
        BUILTIN_PROVIDER_CONFIGS["nvidia"],
    )
    for config in configs:
        if not config.enabled:
            continue
        if config.provider_id == "ollama" and ollama_provider is not None:
            manager.register(ollama_provider)
            continue
        manager.register(create_provider_from_config(config, credential_store=store))


def build_provider_manager(
    settings: LocalAISettings,
    *,
    credential_store: CredentialStore | None = None,
    ollama_provider: OllamaProvider | None = None,
    hardware_probe: Callable[[], HardwareSnapshot] = detect_hardware,
) -> AIProviderManager:
    """Build an ``AIProviderManager`` pre-registered with all built-in providers."""
    store = credential_store or default_credential_store()
    manager = AIProviderManager(
        policy=settings.to_provider_policy(),
        credential_store=store,
        hardware_probe=hardware_probe,
    )
    register_builtin_providers(
        manager,
        settings,
        credential_store=store,
        ollama_provider=ollama_provider,
    )
    return manager


def test_provider_connection(
    manager: AIProviderManager,
    provider_id: str | None = None,
    *,
    model_name: str = "",
    timeout_seconds: float = 3.0,
    hardware_probe: Callable[[], HardwareSnapshot] | None = None,
) -> ProviderStatusReport:
    """Run privacy-aware diagnostics and return a normalized UI status report."""
    target_id = (
        (manager.policy.primary_provider_id if provider_id is None else provider_id).strip().lower()
    )
    if not target_id or manager.get_provider(target_id) is None:
        return ProviderStatusReport(
            provider_id=target_id,
            status="no_provider",
            headline="No provider configured",
            detail=(f"Provider '{target_id or 'none'}' is not registered."),
        )
    try:
        provider = manager.validate_provider_access(target_id)
    except PrivacyPolicyError as error:
        return ProviderStatusReport(
            provider_id=target_id,
            status="cloud_blocked",
            headline="Cloud access blocked",
            detail=str(error),
        )
    except AuthenticationError as error:
        return ProviderStatusReport(
            provider_id=target_id,
            status="auth_failed",
            headline="Authentication failed",
            detail=str(error),
        )
    except ProviderUnavailableError as error:
        return ProviderStatusReport(
            provider_id=target_id,
            status="no_provider",
            headline="No provider configured",
            detail=str(error),
        )

    effective_timeout = (
        max(timeout_seconds, 10.0)
        if not provider.capabilities.local_execution
        else timeout_seconds
    )
    health = manager.check_health(target_id, timeout_seconds=effective_timeout)
    if not health.available:
        err_lower = health.error.lower()
        if any(token in err_lower for token in ("auth", "credential", "401", "403")):
            status: ConnectionStatusCode = "auth_failed"
            headline = "Authentication failed"
        elif "blocked" in err_lower or "consent" in err_lower or "local-only" in err_lower:
            status = "cloud_blocked"
            headline = "Cloud access blocked"
        else:
            status = "unavailable"
            headline = "Unavailable"
        return ProviderStatusReport(
            provider_id=target_id,
            status=status,
            headline=headline,
            detail=health.error or f"Provider '{target_id}' is unreachable.",
            latency_ms=health.latency_ms,
        )

    requested_model = model_name.strip()
    if requested_model and health.models:
        match = next((item for item in health.models if item.name == requested_model), None)
        if match is None:
            examples = ", ".join(item.name for item in health.models[:3])
            hint = f" Try: {examples}" if examples else ""
            return ProviderStatusReport(
                provider_id=target_id,
                status="model_unavailable",
                headline="Model unavailable",
                detail=(
                    f"Model '{requested_model}' was not reported by '{target_id}' "
                    f"({len(health.models)} model(s) discovered).{hint}"
                ),
                models=health.models,
                latency_ms=health.latency_ms,
            )
        if provider.capabilities.local_execution:
            hw = hardware_probe() if hardware_probe is not None else manager._hardware_probe()
            suitability = assess_local_model_suitability(match, hw)
            if not suitability.eligible:
                detail = suitability.reason
                smaller = next(
                    (
                        item.name
                        for item in sorted(
                            health.models,
                            key=lambda m: m.size_bytes or 0,
                            reverse=True,
                        )
                        if item.name != match.name
                        and assess_local_model_suitability(item, hw).eligible
                    ),
                    None,
                )
                if smaller:
                    detail += f" Switch Model to '{smaller}' (fits on this device)."
                return ProviderStatusReport(
                    provider_id=target_id,
                    status="insufficient_resources",
                    headline="Insufficient resources",
                    detail=detail,
                    models=health.models,
                    latency_ms=health.latency_ms,
                )

    model_count = len(health.models)
    version_text = f" {health.version}" if health.version else ""
    return ProviderStatusReport(
        provider_id=target_id,
        status="connected",
        headline="Connected",
        detail=(f"Connected to '{target_id}'{version_text} ({model_count} model(s) available)."),
        models=health.models,
        latency_ms=health.latency_ms,
    )


test_provider_connection.__test__ = False  # type: ignore[attr-defined]


__all__ = [
    "BUILTIN_PROVIDER_CONFIGS",
    "ConnectionStatusCode",
    "ProviderConfig",
    "ProviderStatusReport",
    "ProviderType",
    "build_provider_manager",
    "create_provider_from_config",
    "register_builtin_providers",
    "test_provider_connection",
]
