"""Unit and integration tests for the Day 2 Part 3 universal AI provider core."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

from PySide6.QtCore import QSettings

from paws_ai.core.config import Settings
from paws_ai.core.credentials import (
    ChainedCredentialStore,
    CredentialStoreError,
    EnvCredentialStore,
    WindowsCredentialStore,
    mask_credential,
    normalize_provider_name,
)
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
    PrivacyPolicyError,
    ProviderCapabilities,
    ProviderHealth,
    ProviderUnavailableError,
    RateLimitError,
    RequestCancelledError,
    RequestTimeoutError,
    is_ai_provider,
)
from paws_ai.intelligence.providers.manager import AIProviderManager, ProviderPolicy
from paws_ai.intelligence.providers.ollama import (
    InferenceCancelled,
    LocalAIError,
    LocalAIProvider,
    OllamaInvalidResponseError,
    OllamaModelNotFoundError,
    OllamaProvider,
    OllamaTimeoutError,
    OllamaUnavailableError,
)
from paws_ai.intelligence.providers.resources import (
    HardwareSnapshot,
    assess_local_model_suitability,
    detect_gpu_memory,
    estimate_kv_cache_bytes,
    estimate_model_memory_bytes,
)
from paws_ai.intelligence.settings import LocalAISettings, resolve_local_ai_settings
from paws_ai.intelligence.settings_store import LocalAISettingsStore
from paws_ai.intelligence.summaries.builder import (
    RECOMMENDATION_KEYS,
    build_summary_with_optional_ai,
)
from paws_ai.monitoring.models import ActivityObservation

_GIB = 1024**3


class _FakeProvider:
    """Minimal protocol-compliant fake provider for contract & manager tests."""

    def __init__(
        self,
        provider_id: str,
        capabilities: ProviderCapabilities,
        *,
        models: tuple[ModelInfo, ...] = (),
        health_error: AIProviderError | None = None,
        generate_result: AIResponse | None = None,
        generate_error: AIProviderError | None = None,
        embed_result: EmbeddingResponse | None = None,
    ) -> None:
        self._provider_id = provider_id
        self._capabilities = capabilities
        self._models = models
        self._health_error = health_error
        self._generate_result = generate_result
        self._generate_error = generate_error
        self._embed_result = embed_result
        self.health_calls = 0
        self.generate_calls = 0
        self.embed_calls = 0
        self.cancelled = 0
        self.last_request: AIRequest | None = None

    @property
    def provider_id(self) -> str:
        return self._provider_id

    @property
    def capabilities(self) -> ProviderCapabilities:
        return self._capabilities

    def check_health(self, *, timeout_seconds: float = 3.0) -> ProviderHealth:
        del timeout_seconds
        self.health_calls += 1
        if self._health_error is not None:
            raise self._health_error
        return ProviderHealth(
            provider_id=self._provider_id,
            available=True,
            version="1.0.0",
            models=self._models,
            latency_ms=1.5,
        )

    def list_models(self, *, timeout_seconds: float = 3.0) -> tuple[ModelInfo, ...]:
        del timeout_seconds
        return self._models

    def generate(
        self,
        request: AIRequest,
        *,
        request_guard: Callable[[], bool] | None = None,
    ) -> AIResponse:
        self.generate_calls += 1
        self.last_request = request
        if request_guard is not None and not request_guard():
            raise RequestCancelledError("Cancelled by guard.", provider_id=self._provider_id)
        if self._generate_error is not None:
            raise self._generate_error
        if self._generate_result is not None:
            return self._generate_result
        return AIResponse(
            text='{"ok": true}',
            parsed_json={"ok": True},
            latency_seconds=0.05,
            provider_id=self._provider_id,
            model=request.model,
        )

    def embed(self, request: EmbeddingRequest) -> EmbeddingResponse:
        self.embed_calls += 1
        if self._embed_result is not None:
            return self._embed_result
        return EmbeddingResponse(
            vectors=tuple((0.1, 0.2) for _ in request.texts),
            dimensions=2,
            provider_id=self._provider_id,
            model=request.model,
            latency_seconds=0.02,
        )

    def cancel_current_request(self) -> None:
        self.cancelled += 1


class _MemoryCredentialStore:
    def __init__(self, initial: dict[str, str] | None = None) -> None:
        self._data = dict(initial or {})

    def get(self, provider: str) -> str | None:
        return self._data.get(normalize_provider_name(provider))

    def set(self, provider: str, value: str) -> None:
        self._data[normalize_provider_name(provider)] = value

    def delete(self, provider: str) -> None:
        self._data.pop(normalize_provider_name(provider), None)


class _FakeWin32Backend:
    """In-memory fake for WindowsCredentialStore backend hooks."""

    def __init__(self) -> None:
        self.entries: dict[str, str] = {}
        self.fail_with: str | None = None

    def read(self, target_name: str) -> str | None:
        if self.fail_with is not None:
            raise CredentialStoreError(self.fail_with)
        return self.entries.get(target_name)

    def write(self, target_name: str, secret: str) -> None:
        if self.fail_with is not None:
            raise CredentialStoreError(self.fail_with)
        self.entries[target_name] = secret

    def delete(self, target_name: str) -> None:
        if self.fail_with is not None:
            raise CredentialStoreError(self.fail_with)
        self.entries.pop(target_name, None)


def _fake_http_response(status: int, body: bytes) -> MagicMock:
    response = MagicMock()
    response.status = status
    response.read.return_value = body
    return response


class ProviderContractTests(unittest.TestCase):
    def test_valid_registration_and_magicmock_rejection(self) -> None:
        fake = _FakeProvider(
            "local-test",
            ProviderCapabilities(text_generation=True, structured_json=True),
        )
        manager = AIProviderManager(providers=(fake,))
        self.assertEqual(manager.list_providers(), ("local-test",))
        self.assertIs(manager.get_provider("LOCAL-TEST"), fake)
        self.assertTrue(is_ai_provider(fake))
        self.assertFalse(is_ai_provider(MagicMock()))
        with self.assertRaises(TypeError):
            manager.register(MagicMock())

    def test_request_validation(self) -> None:
        with self.assertRaises(ValueError):
            AIRequest(model="  ", system_prompt="s", user_prompt="u")
        with self.assertRaises(ValueError):
            AIRequest(model="m", system_prompt="s", user_prompt="u", temperature=-0.1)
        with self.assertRaises(ValueError):
            AIRequest(model="m", system_prompt="s", user_prompt="u", max_output_tokens=0)
        with self.assertRaises(ValueError):
            AIRequest(model="m", system_prompt="s", user_prompt="u", timeout_seconds=0.0)
        with self.assertRaises(ValueError):
            AIRequest(
                model="m",
                system_prompt="s",
                user_prompt="u",
                response_format="xml",  # type: ignore[arg-type]
            )
        with self.assertRaises(ValueError):
            EmbeddingRequest(model="m", texts=())

    def test_unsupported_capabilities_raise_normalized_error(self) -> None:
        text_only = _FakeProvider(
            "text-only",
            ProviderCapabilities(text_generation=True, structured_json=False, embeddings=False),
        )
        manager = AIProviderManager(
            policy=ProviderPolicy(primary_provider_id="text-only"),
            providers=(text_only,),
        )
        with self.assertRaises(CapabilityNotSupportedError):
            manager.generate(
                AIRequest(model="m", system_prompt="s", user_prompt="u", response_format="json"),
                check_resources=False,
            )
        with self.assertRaises(CapabilityNotSupportedError):
            manager.embed(EmbeddingRequest(model="m", texts=("hello",)))

    def test_invalid_json_response_normalized(self) -> None:
        bad = _FakeProvider(
            "bad-json",
            ProviderCapabilities(text_generation=True, structured_json=True),
            generate_result=AIResponse(
                text="not-json",
                parsed_json=None,
                latency_seconds=0.01,
                provider_id="bad-json",
                model="m",
            ),
        )
        manager = AIProviderManager(
            policy=ProviderPolicy(primary_provider_id="bad-json"),
            providers=(bad,),
        )
        with self.assertRaises(InvalidResponseError):
            manager.generate(
                AIRequest(model="m", system_prompt="s", user_prompt="u", response_format="json"),
                check_resources=False,
            )

    def test_timeout_and_cancellation_propagate(self) -> None:
        timed_out = _FakeProvider(
            "slow",
            ProviderCapabilities(text_generation=True, structured_json=True),
            generate_error=RequestTimeoutError("Timed out.", provider_id="slow"),
        )
        manager = AIProviderManager(
            policy=ProviderPolicy(primary_provider_id="slow"),
            providers=(timed_out,),
        )
        with self.assertRaises(RequestTimeoutError) as ctx:
            manager.generate(
                AIRequest(model="m", system_prompt="s", user_prompt="u"),
                check_resources=False,
            )
        self.assertTrue(ctx.exception.retryable)

        ok = _FakeProvider(
            "ok",
            ProviderCapabilities(text_generation=True, structured_json=True),
        )
        manager.register(ok)
        with self.assertRaises(RequestCancelledError):
            manager.generate(
                AIRequest(model="m", system_prompt="s", user_prompt="u"),
                provider_id="ok",
                request_guard=lambda: False,
                check_resources=False,
            )
        manager.cancel_current_request()
        self.assertEqual(timed_out.cancelled, 1)
        self.assertEqual(ok.cancelled, 1)


class ResourceAssessmentTests(unittest.TestCase):
    def test_4gb_ram_no_gpu_skips_local_models(self) -> None:
        hw = HardwareSnapshot(total_ram_bytes=4 * _GIB, available_ram_bytes=int(1.2 * _GIB))
        small_model = ModelInfo(name="qwen3:0.6b", size_bytes=int(0.5 * _GIB), local=True)
        result = assess_local_model_suitability(small_model, hw)
        self.assertFalse(result.eligible)
        self.assertEqual(result.reason_code, "insufficient_memory")
        self.assertIn("1.2 GiB", result.reason)

    def test_8gb_ram_allows_small_model_and_rejects_large_model(self) -> None:
        hw = HardwareSnapshot(total_ram_bytes=8 * _GIB, available_ram_bytes=3 * _GIB)
        small_model = ModelInfo(name="qwen3:0.6b", size_bytes=int(0.5 * _GIB), local=True)
        large_model = ModelInfo(name="qwen3:8b", size_bytes=int(4.9 * _GIB), local=True)
        self.assertTrue(assess_local_model_suitability(small_model, hw).eligible)
        large_result = assess_local_model_suitability(large_model, hw)
        self.assertFalse(large_result.eligible)
        self.assertEqual(large_result.reason_code, "insufficient_memory")

    def test_16gb_ram_with_and_without_gpu(self) -> None:
        model = ModelInfo(name="qwen3:8b", size_bytes=int(4.8 * _GIB), local=True)
        cpu_only = HardwareSnapshot(total_ram_bytes=16 * _GIB, available_ram_bytes=2 * _GIB)
        self.assertFalse(assess_local_model_suitability(model, cpu_only).eligible)

        with_gpu = HardwareSnapshot(
            total_ram_bytes=16 * _GIB,
            available_ram_bytes=2 * _GIB,
            gpu_available=True,
            gpu_name="RTX 4070",
            gpu_total_vram_bytes=8 * _GIB,
            gpu_free_vram_bytes=7 * _GIB,
        )
        gpu_result = assess_local_model_suitability(model, with_gpu)
        self.assertTrue(gpu_result.eligible)
        self.assertTrue(gpu_result.using_gpu)
        self.assertEqual(gpu_result.reason_code, "ok_gpu")

    def test_unknown_model_size_missing_model_and_unavailable_hardware(self) -> None:
        hw = HardwareSnapshot(total_ram_bytes=16 * _GIB, available_ram_bytes=12 * _GIB)
        self.assertEqual(assess_local_model_suitability(None, hw).reason_code, "no_model")
        unknown = ModelInfo(name="custom:unknown", size_bytes=None, local=True)
        self.assertEqual(
            assess_local_model_suitability(unknown, hw).reason_code,
            "unknown_model_size",
        )
        no_hw = HardwareSnapshot(total_ram_bytes=None, available_ram_bytes=None)
        known = ModelInfo(name="qwen3:0.6b", size_bytes=int(0.5 * _GIB), local=True)
        self.assertEqual(
            assess_local_model_suitability(known, no_hw).reason_code,
            "hardware_unavailable",
        )

    def test_kv_cache_scales_with_context_and_gpu_probe_fails_soft(self) -> None:
        kv_2k = estimate_kv_cache_bytes(5 * _GIB, num_ctx=2048)
        kv_8k = estimate_kv_cache_bytes(5 * _GIB, num_ctx=8192)
        self.assertGreater(kv_8k, kv_2k)
        total, kv = estimate_model_memory_bytes(5 * _GIB, num_ctx=2048)
        self.assertEqual(total, 5 * _GIB + kv + _GIB)
        with patch("paws_ai.intelligence.providers.resources.shutil.which", return_value=None):
            self.assertEqual(detect_gpu_memory(), (False, "", None, None))


class CredentialStoreTests(unittest.TestCase):
    def test_windows_store_round_trip_with_mock_backend(self) -> None:
        backend = _FakeWin32Backend()
        store = WindowsCredentialStore(_backend=backend)
        self.assertIsNone(store.get("openai"))
        store.set("OpenAI", "  sk-test-1234567890  ")
        self.assertEqual(store.get("openai"), "sk-test-1234567890")
        self.assertIn("PAWS_AI/openai", backend.entries)
        store.delete("openai")
        self.assertIsNone(store.get("openai"))

    def test_env_fallback_and_chained_store(self) -> None:
        backend = _FakeWin32Backend()
        primary = WindowsCredentialStore(_backend=backend)
        primary.set("openai", "sk-vault-999999")
        env_store = EnvCredentialStore({"PAWS_OPENAI_API_KEY": "sk-env-override-1111"})
        chained = ChainedCredentialStore(env_store, primary)
        self.assertEqual(chained.get("openai"), "sk-env-override-1111")
        with self.assertRaises(CredentialStoreError):
            env_store.set("openai", "sk-blocked")
        with self.assertRaises(CredentialStoreError):
            env_store.delete("openai")
        chained.set("gemini", "AIza-secret-8888")
        self.assertEqual(primary.get("gemini"), "AIza-secret-8888")

    def test_masking_and_non_leaking_errors(self) -> None:
        self.assertEqual(mask_credential(None), "")
        self.assertEqual(mask_credential("   "), "")
        self.assertEqual(mask_credential("short"), "****")
        self.assertEqual(mask_credential("sk-proj-1234567890abcd"), "sk-...abcd")

        secret = "sk-super-secret-value-9876"
        backend = _FakeWin32Backend()
        backend.fail_with = "Windows Credential Manager write failed (error 5)."
        store = WindowsCredentialStore(_backend=backend)
        with self.assertRaises(CredentialStoreError) as ctx:
            store.set("openai", secret)
        self.assertNotIn(secret, str(ctx.exception))

    def test_non_windows_fails_explicitly_without_plaintext_fallback(self) -> None:
        store = WindowsCredentialStore()
        with patch("paws_ai.core.credentials.sys.platform", "linux"):
            with self.assertRaises(CredentialStoreError):
                store.get("openai")
            with self.assertRaises(CredentialStoreError):
                store.set("openai", "sk-secret")


class PrivacyAndRoutingTests(unittest.TestCase):
    def _cloud_provider(self, provider_id: str = "cloud-test") -> _FakeProvider:
        return _FakeProvider(
            provider_id,
            ProviderCapabilities(
                text_generation=True,
                structured_json=True,
                local_execution=False,
                requires_api_key=True,
            ),
        )

    def _local_provider(
        self,
        provider_id: str = "local-test",
        *,
        error: AIProviderError | None = None,
    ) -> _FakeProvider:
        return _FakeProvider(
            provider_id,
            ProviderCapabilities(
                text_generation=True,
                structured_json=True,
                model_inventory=True,
                local_execution=True,
                requires_api_key=False,
            ),
            models=(ModelInfo(name="small", size_bytes=int(0.5 * _GIB), local=True),),
            generate_error=error,
        )

    def test_cloud_blocked_in_local_only_mode(self) -> None:
        cloud = self._cloud_provider()
        creds = _MemoryCredentialStore({"cloud-test": "sk-key-123456"})
        manager = AIProviderManager(
            policy=ProviderPolicy(
                local_only_mode=True,
                cloud_consent_granted=True,
                primary_provider_id="cloud-test",
            ),
            credential_store=creds,
            providers=(cloud,),
        )
        health = manager.check_health()
        self.assertFalse(health.available)
        self.assertEqual(cloud.health_calls, 0)
        with self.assertRaises(PrivacyPolicyError):
            manager.generate(AIRequest(model="gpt", system_prompt="s", user_prompt="u"))
        self.assertEqual(cloud.generate_calls, 0)

    def test_cloud_blocked_without_explicit_consent(self) -> None:
        cloud = self._cloud_provider()
        creds = _MemoryCredentialStore({"cloud-test": "sk-key-123456"})
        manager = AIProviderManager(
            policy=ProviderPolicy(
                local_only_mode=False,
                cloud_consent_granted=False,
                primary_provider_id="cloud-test",
            ),
            credential_store=creds,
            providers=(cloud,),
        )
        with self.assertRaises(PrivacyPolicyError):
            manager.generate(AIRequest(model="gpt", system_prompt="s", user_prompt="u"))
        self.assertEqual(cloud.generate_calls, 0)

    def test_cloud_permitted_with_consent_and_credentials(self) -> None:
        cloud = self._cloud_provider()
        creds = _MemoryCredentialStore({"cloud-test": "sk-key-123456"})
        manager = AIProviderManager(
            policy=ProviderPolicy(
                local_only_mode=False,
                cloud_consent_granted=True,
                primary_provider_id="cloud-test",
            ),
            credential_store=creds,
            providers=(cloud,),
        )
        response = manager.generate(
            AIRequest(model="gpt", system_prompt="s", user_prompt="u", response_format="json")
        )
        self.assertEqual(response.provider_id, "cloud-test")
        self.assertEqual(cloud.generate_calls, 1)

    def test_missing_cloud_credentials_raise_auth_error(self) -> None:
        cloud = self._cloud_provider()
        manager = AIProviderManager(
            policy=ProviderPolicy(
                local_only_mode=False,
                cloud_consent_granted=True,
                primary_provider_id="cloud-test",
            ),
            credential_store=_MemoryCredentialStore(),
            providers=(cloud,),
        )
        with self.assertRaises(AuthenticationError):
            manager.generate(AIRequest(model="gpt", system_prompt="s", user_prompt="u"))
        self.assertEqual(cloud.generate_calls, 0)

    def test_no_silent_local_to_cloud_fallback(self) -> None:
        local = self._local_provider(error=ProviderUnavailableError("down", provider_id="local"))
        cloud = self._cloud_provider()
        creds = _MemoryCredentialStore({"cloud-test": "sk-key-123456"})
        manager = AIProviderManager(
            policy=ProviderPolicy(
                local_only_mode=False,
                cloud_consent_granted=True,
                primary_provider_id="local-test",
                fallback_provider_id="cloud-test",
                fallback_model="gpt",
                allow_local_to_cloud_fallback=False,
            ),
            credential_store=creds,
            hardware_probe=lambda: HardwareSnapshot(
                total_ram_bytes=16 * _GIB,
                available_ram_bytes=8 * _GIB,
            ),
            providers=(local, cloud),
        )
        with self.assertRaises(ProviderUnavailableError):
            manager.generate(AIRequest(model="small", system_prompt="s", user_prompt="u"))
        self.assertEqual(cloud.generate_calls, 0)

        # When explicitly permitted, fallback succeeds.
        manager.update_policy(
            ProviderPolicy(
                local_only_mode=False,
                cloud_consent_granted=True,
                primary_provider_id="local-test",
                fallback_provider_id="cloud-test",
                fallback_model="gpt",
                allow_local_to_cloud_fallback=True,
            )
        )
        response = manager.generate(AIRequest(model="small", system_prompt="s", user_prompt="u"))
        self.assertEqual(response.provider_id, "cloud-test")
        self.assertEqual(cloud.generate_calls, 1)

    def test_local_provider_works_in_local_only_mode_with_rate_limit_fallback(self) -> None:
        primary = self._local_provider(
            "local-a",
            error=RateLimitError("busy", provider_id="local-a"),
        )
        secondary = self._local_provider("local-b")
        manager = AIProviderManager(
            policy=ProviderPolicy(
                local_only_mode=True,
                primary_provider_id="local-a",
                fallback_provider_id="local-b",
                fallback_model="small",
            ),
            hardware_probe=lambda: HardwareSnapshot(
                total_ram_bytes=16 * _GIB,
                available_ram_bytes=8 * _GIB,
            ),
            providers=(primary, secondary),
        )
        response = manager.generate(AIRequest(model="small", system_prompt="s", user_prompt="u"))
        self.assertEqual(response.provider_id, "local-b")
        self.assertIsInstance(
            manager.generate(
                AIRequest(model="small", system_prompt="s", user_prompt="u"),
                provider_id="local-b",
            ),
            AIResponse,
        )


class OllamaProviderAndConfigTests(unittest.TestCase):
    def test_ollama_normalizes_schemeless_host_port_and_rejects_bad_schemes(self) -> None:
        provider = OllamaProvider(base_url="127.0.0.1:11434")
        self.assertEqual(provider.base_url, "http://127.0.0.1:11434")
        ipv6 = OllamaProvider(base_url="[::1]:11435")
        self.assertEqual(ipv6.base_url, "http://[::1]:11435")
        for bad in ("ftp://127.0.0.1:11434", "https://127.0.0.1:11434", "ftp:invalid"):
            with self.assertRaises(ValueError):
                OllamaProvider(base_url=bad)

    def test_ollama_implements_protocol_and_maps_errors(self) -> None:
        provider = OllamaProvider(base_url="http://127.0.0.1:11435")
        self.assertIs(LocalAIProvider, OllamaProvider)
        self.assertTrue(is_ai_provider(provider))
        self.assertEqual(provider.provider_id, "ollama")
        self.assertEqual(provider.base_url, "http://127.0.0.1:11435")
        self.assertTrue(provider.capabilities.local_execution)
        self.assertTrue(provider.capabilities.structured_json)
        self.assertTrue(provider.capabilities.embeddings)

        # HTTP 404 -> OllamaModelNotFoundError & LocalAIError
        conn_404 = MagicMock()
        conn_404.getresponse.return_value = _fake_http_response(404, b"{}")
        with (
            patch(
                "paws_ai.intelligence.providers.ollama.http.client.HTTPConnection",
                return_value=conn_404,
            ),
            self.assertRaises(OllamaModelNotFoundError) as ctx,
        ):
            provider.generate(
                AIRequest(model="missing", system_prompt="s", user_prompt="u")
            )
        self.assertIsInstance(ctx.exception, ModelNotFoundError)
        self.assertIsInstance(ctx.exception, LocalAIError)

        # TimeoutError -> OllamaTimeoutError & LocalAIError
        conn_timeout = MagicMock()
        conn_timeout.getresponse.side_effect = TimeoutError("timed out")
        with (
            patch(
                "paws_ai.intelligence.providers.ollama.http.client.HTTPConnection",
                return_value=conn_timeout,
            ),
            self.assertRaises(OllamaTimeoutError) as ctx_t,
        ):
            provider.generate(
                AIRequest(model="m", system_prompt="s", user_prompt="u")
            )
        self.assertIsInstance(ctx_t.exception, RequestTimeoutError)
        self.assertIn("TimeoutError", str(ctx_t.exception))

        # OSError -> OllamaUnavailableError & LocalAIError
        conn_down = MagicMock()
        conn_down.request.side_effect = OSError("refused")
        with (
            patch(
                "paws_ai.intelligence.providers.ollama.http.client.HTTPConnection",
                return_value=conn_down,
            ),
            self.assertRaises(OllamaUnavailableError) as ctx_u,
        ):
            provider.list_models()
        self.assertIsInstance(ctx_u.exception, ProviderUnavailableError)

        # Malformed JSON -> OllamaInvalidResponseError & LocalAIError
        payload = json.dumps({"message": {"content": "{bad"}}).encode("utf-8")
        conn_bad = MagicMock()
        conn_bad.getresponse.return_value = _fake_http_response(200, payload)
        with (
            patch(
                "paws_ai.intelligence.providers.ollama.http.client.HTTPConnection",
                return_value=conn_bad,
            ),
            self.assertRaises(OllamaInvalidResponseError) as ctx_i,
        ):
            provider.generate(
                AIRequest(
                    model="m",
                    system_prompt="s",
                    user_prompt="u",
                    response_format="json",
                )
            )
        self.assertIsInstance(ctx_i.exception, InvalidResponseError)

        # Cancelled by guard -> InferenceCancelled & RequestCancelledError
        with self.assertRaises(InferenceCancelled) as ctx_c:
            provider.generate(
                AIRequest(model="m", system_prompt="s", user_prompt="u"),
                request_guard=lambda: False,
            )
        self.assertIsInstance(ctx_c.exception, RequestCancelledError)

    def test_ollama_generate_and_embed_via_manager(self) -> None:
        provider = OllamaProvider()
        chat_body = json.dumps(
            {
                "message": {"content": json.dumps({k: ["ok"] for k in RECOMMENDATION_KEYS})},
                "prompt_eval_count": 20,
                "eval_count": 10,
            }
        ).encode("utf-8")
        conn_chat = MagicMock()
        conn_chat.getresponse.return_value = _fake_http_response(200, chat_body)
        manager = AIProviderManager(
            policy=ProviderPolicy(primary_provider_id="ollama", local_only_mode=True),
            providers=(provider,),
        )
        obs = ActivityObservation(
            observed_at=datetime(2026, 12, 20, 10, 0, tzinfo=UTC),
            application="Code.exe",
            process_name="code.exe",
            window_title="main.py",
            ocr_text=None,
            activity_category="coding",
            confidence=0.9,
            duration_seconds=300.0,
            is_idle=False,
        )
        with patch(
            "paws_ai.intelligence.providers.ollama.http.client.HTTPConnection",
            return_value=conn_chat,
        ):
            generate_summary = build_summary_with_optional_ai(
                manager,
                lambda: LocalAISettings(local_ai_enabled=True, model_name="qwen3:0.6b"),
            )
            summary = generate_summary(date(2026, 12, 20), [obs], obs.observed_at)
        self.assertEqual(summary.payload["ai_summary_status"], "generated")
        self.assertEqual(summary.payload["achievements"], ["ok"])

        embed_body = json.dumps({"embeddings": [[0.1, 0.2, 0.3]]}).encode("utf-8")
        conn_embed = MagicMock()
        conn_embed.getresponse.return_value = _fake_http_response(200, embed_body)
        with patch(
            "paws_ai.intelligence.providers.ollama.http.client.HTTPConnection",
            return_value=conn_embed,
        ):
            embed_resp = manager.embed(EmbeddingRequest(model="nomic-embed", texts=("hello",)))
        self.assertEqual(embed_resp.dimensions, 3)
        self.assertEqual(embed_resp.vectors, ((0.1, 0.2, 0.3),))

    def test_settings_env_and_qsettings_round_trip_without_secrets(self) -> None:
        env = {
            "PAWS_AI_PROVIDER": "ollama",
            "PAWS_AI_FALLBACK_PROVIDER": "ollama",
            "PAWS_AI_FALLBACK_MODEL": "qwen3:0.6b",
            "PAWS_LOCAL_ONLY": "1",
            "PAWS_CLOUD_CONSENT": "0",
            "PAWS_OLLAMA_BASE_URL": "http://127.0.0.1:11439",
        }
        with patch.dict(os.environ, env, clear=False):
            config = Settings.from_environment()
        self.assertEqual(config.ollama_base_url, "http://127.0.0.1:11439")
        resolved = resolve_local_ai_settings(config, LocalAISettings())
        self.assertEqual(resolved.fallback_provider_id, "ollama")
        self.assertEqual(resolved.fallback_model_name, "qwen3:0.6b")
        self.assertTrue(resolved.local_only_mode)
        self.assertFalse(resolved.cloud_consent_granted)

        with tempfile.TemporaryDirectory() as directory:
            ini_path = Path(directory) / "settings.ini"
            qt_settings = QSettings(str(ini_path), QSettings.Format.IniFormat)
            store = LocalAISettingsStore(qt_settings)
            saved = LocalAISettings(
                local_ai_enabled=True,
                model_name="qwen3:0.6b",
                provider_id="ollama",
                fallback_provider_id="openai",
                fallback_model_name="gpt-4o-mini",
                local_only_mode=True,
                cloud_consent_granted=False,
            )
            store.save(saved)
            loaded = store.load()
            self.assertEqual(loaded, saved)
            content = ini_path.read_text(encoding="utf-8").lower()
            self.assertNotIn("api_key", content)
            self.assertNotIn("apikey", content)
            self.assertNotIn("secret", content)


if __name__ == "__main__":
    unittest.main()
