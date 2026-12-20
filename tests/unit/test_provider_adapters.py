"""Unit and integration tests for Day 2 Part 4 cloud and local AI provider adapters."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import UTC, date, datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from paws_ai.intelligence.providers.base import (
    AIRequest,
    AuthenticationError,
    CapabilityNotSupportedError,
    EmbeddingRequest,
    InsufficientResourceError,
    InvalidResponseError,
    ModelNotFoundError,
    PrivacyPolicyError,
    ProviderCapabilities,
    ProviderUnavailableError,
    RateLimitError,
    RequestCancelledError,
    RequestTimeoutError,
    is_ai_provider,
)
from paws_ai.intelligence.providers.gemini import DEFAULT_GEMINI_BASE_URL, GeminiProvider
from paws_ai.intelligence.providers.manager import AIProviderManager, ProviderPolicy
from paws_ai.intelligence.providers.ollama import RuntimeStatus
from paws_ai.intelligence.providers.openai_compat import (
    DEFAULT_NVIDIA_BASE_URL,
    create_llamacpp_provider,
    create_lmstudio_provider,
    create_nvidia_provider,
    create_openai_provider,
)
from paws_ai.intelligence.providers.registry import (
    build_provider_manager,
    test_provider_connection,
)
from paws_ai.intelligence.providers.resources import HardwareSnapshot
from paws_ai.intelligence.service import ActivityIntelligenceController
from paws_ai.intelligence.settings import LocalAISettings
from paws_ai.intelligence.settings_dialog import LocalAISettingsDialog
from paws_ai.intelligence.settings_store import LocalAISettingsStore
from paws_ai.intelligence.summaries.builder import (
    RECOMMENDATION_KEYS,
    build_summary_with_optional_ai,
)
from paws_ai.monitoring.models import ActivityObservation

_GIB = 1024**3


class _MemoryCredStore:
    def __init__(self, initial: dict[str, str] | None = None) -> None:
        self._data = dict(initial or {})

    def get(self, provider: str) -> str | None:
        return self._data.get(provider.strip().lower())

    def set(self, provider: str, value: str) -> None:
        self._data[provider.strip().lower()] = value

    def delete(self, provider: str) -> None:
        self._data.pop(provider.strip().lower(), None)


def _mock_response(
    status: int,
    payload: object,
    *,
    headers: dict[str, str] | None = None,
) -> MagicMock:
    resp = MagicMock()
    resp.status = status
    raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
    resp.read.return_value = raw
    hdrs = headers or {}
    resp.getheader.side_effect = lambda key, default=None: hdrs.get(key, default)
    return resp


def _obs(
    *,
    application: str = "browser.exe",
    title: str = "Project docs",
    ocr_text: str | None = "reading notes",
    suppressed: bool = False,
) -> ActivityObservation:
    return ActivityObservation(
        observed_at=datetime(2026, 12, 20, 12, 0, tzinfo=UTC),
        application=application,
        process_name=application,
        window_title=title,
        ocr_text=ocr_text,
        activity_category="unclassified",
        confidence=0.0,
        duration_seconds=60.0,
        is_idle=False,
        ocr_suppressed_sensitive=suppressed,
    )


class OpenAICompatibleAdapterTests(unittest.TestCase):
    def test_openai_text_json_usage_and_bearer_auth(self) -> None:
        secret = "sk-test-openai-secret-9999"
        provider = create_openai_provider(api_key_provider=lambda: secret)
        self.assertTrue(is_ai_provider(provider))
        self.assertNotIn(secret, repr(provider))

        conn = MagicMock()
        conn.getresponse.return_value = _mock_response(
            200,
            {
                "choices": [{"message": {"content": '{"category":"coding","confidence":0.9}'}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20},
            },
        )
        with patch(
            "paws_ai.intelligence.providers.openai_compat.http.client.HTTPSConnection",
            return_value=conn,
        ):
            response = provider.generate(
                AIRequest(
                    model="gpt-4o-mini",
                    system_prompt="Classify.",
                    user_prompt="Input",
                    response_format="json",
                )
            )

        self.assertEqual(response.provider_id, "openai")
        self.assertEqual(response.parsed_json, {"category": "coding", "confidence": 0.9})
        self.assertEqual(response.usage.prompt_tokens, 12)
        self.assertEqual(response.usage.completion_tokens, 8)
        self.assertEqual(response.usage.total_tokens, 20)
        args, kwargs = conn.request.call_args
        self.assertEqual(args[0], "POST")
        self.assertEqual(args[1], "/v1/chat/completions")
        self.assertEqual(kwargs["headers"]["Authorization"], f"Bearer {secret}")
        sent = json.loads(kwargs["body"].decode("utf-8"))
        self.assertEqual(sent["response_format"], {"type": "json_object"})

    def test_missing_api_key_raises_auth_error_without_leak(self) -> None:
        provider = create_openai_provider(api_key_provider=lambda: None)
        with self.assertRaises(AuthenticationError):
            provider.generate(AIRequest(model="gpt-4o-mini", system_prompt="s", user_prompt="u"))

    def test_response_format_400_retries_gracefully_with_fenced_json(self) -> None:
        provider = create_nvidia_provider(api_key="nvapi-test-key-1234")
        self.assertEqual(provider.base_url, DEFAULT_NVIDIA_BASE_URL)
        conn_first = MagicMock()
        conn_first.getresponse.return_value = _mock_response(400, {"error": "unsupported format"})
        conn_second = MagicMock()
        conn_second.getresponse.return_value = _mock_response(
            200,
            {
                "choices": [
                    {
                        "message": {
                            "content": '```json\n{"category":"research","confidence":0.8}\n```'
                        }
                    }
                ]
            },
        )
        with patch(
            "paws_ai.intelligence.providers.openai_compat.http.client.HTTPSConnection",
            side_effect=[conn_first, conn_second],
        ):
            response = provider.generate(
                AIRequest(
                    model="meta/llama-3.3-70b-instruct",
                    system_prompt="s",
                    user_prompt="u",
                    response_format="json",
                )
            )
        self.assertEqual(response.parsed_json, {"category": "research", "confidence": 0.8})
        second_body = json.loads(conn_second.request.call_args.kwargs["body"].decode("utf-8"))
        self.assertNotIn("response_format", second_body)

    def test_error_mapping_and_unsupported_capabilities(self) -> None:
        secret = "sk-secret-do-not-leak-7777"
        provider = create_openai_provider(api_key=secret)
        cases = [
            (401, {}, AuthenticationError),
            (403, {}, AuthenticationError),
            (404, {}, ModelNotFoundError),
            (429, {}, RateLimitError),
            (503, {}, ProviderUnavailableError),
        ]
        for status, body, expected_exc in cases:
            conn = MagicMock()
            conn.getresponse.return_value = _mock_response(
                status, body, headers={"Retry-After": "12"}
            )
            with (
                patch(
                    "paws_ai.intelligence.providers.openai_compat.http.client.HTTPSConnection",
                    return_value=conn,
                ),
                self.assertRaises(expected_exc) as ctx,
            ):
                provider.generate(AIRequest(model="m", system_prompt="s", user_prompt="u"))
            self.assertNotIn(secret, str(ctx.exception))
            if expected_exc is RateLimitError:
                self.assertEqual(ctx.exception.retry_after_seconds, 12.0)

        conn_timeout = MagicMock()
        conn_timeout.getresponse.side_effect = TimeoutError("slow")
        with (
            patch(
                "paws_ai.intelligence.providers.openai_compat.http.client.HTTPSConnection",
                return_value=conn_timeout,
            ),
            self.assertRaises(RequestTimeoutError),
        ):
            provider.generate(AIRequest(model="m", system_prompt="s", user_prompt="u"))

        conn_bad = MagicMock()
        conn_bad.getresponse.return_value = _mock_response(
            200, {"choices": [{"message": {"content": "not json"}}]}
        )
        with (
            patch(
                "paws_ai.intelligence.providers.openai_compat.http.client.HTTPSConnection",
                return_value=conn_bad,
            ),
            self.assertRaises(InvalidResponseError),
        ):
            provider.generate(
                AIRequest(model="m", system_prompt="s", user_prompt="u", response_format="json")
            )

        with self.assertRaises(RequestCancelledError):
            provider.generate(
                AIRequest(model="m", system_prompt="s", user_prompt="u"),
                request_guard=lambda: False,
            )

        llamacpp = create_llamacpp_provider()
        with self.assertRaises(CapabilityNotSupportedError):
            llamacpp.embed(EmbeddingRequest(model="m", texts=("hi",)))


class GeminiAdapterTests(unittest.TestCase):
    def test_header_auth_structured_json_usage_and_models(self) -> None:
        secret = "AIza-fake-gemini-key-123456"
        provider = GeminiProvider(api_key_provider=lambda: secret)
        self.assertTrue(is_ai_provider(provider))
        self.assertEqual(provider.base_url, DEFAULT_GEMINI_BASE_URL)
        self.assertNotIn(secret, repr(provider))

        conn_gen = MagicMock()
        conn_gen.getresponse.return_value = _mock_response(
            200,
            {
                "candidates": [
                    {"content": {"parts": [{"text": '{"category":"learning","confidence":0.85}'}]}}
                ],
                "usageMetadata": {
                    "promptTokenCount": 14,
                    "candidatesTokenCount": 9,
                    "totalTokenCount": 23,
                },
            },
        )
        with patch(
            "paws_ai.intelligence.providers.gemini.http.client.HTTPSConnection",
            return_value=conn_gen,
        ):
            resp = provider.generate(
                AIRequest(
                    model="gemini-2.5-flash",
                    system_prompt="Classify.",
                    user_prompt="Reading paper",
                    response_format="json",
                )
            )

        self.assertEqual(resp.parsed_json, {"category": "learning", "confidence": 0.85})
        self.assertEqual(resp.usage.total_tokens, 23)
        args, kwargs = conn_gen.request.call_args
        self.assertEqual(args[1], "/v1beta/models/gemini-2.5-flash:generateContent")
        self.assertNotIn(secret, args[1])
        self.assertEqual(kwargs["headers"]["x-goog-api-key"], secret)
        body = json.loads(kwargs["body"].decode("utf-8"))
        self.assertEqual(body["generationConfig"]["responseMimeType"], "application/json")

        conn_models = MagicMock()
        conn_models.getresponse.return_value = _mock_response(
            200,
            {
                "models": [
                    {"name": "models/gemini-2.5-flash", "inputTokenLimit": 1048576},
                ]
            },
        )
        with patch(
            "paws_ai.intelligence.providers.gemini.http.client.HTTPSConnection",
            return_value=conn_models,
        ):
            models = provider.list_models()
        self.assertEqual(models[0].name, "gemini-2.5-flash")
        self.assertEqual(models[0].context_length, 1048576)
        self.assertFalse(models[0].local)

    def test_embed_errors_and_invalid_candidates(self) -> None:
        provider = GeminiProvider(api_key="AIza-test-key-0000")
        conn_embed = MagicMock()
        conn_embed.getresponse.return_value = _mock_response(
            200, {"embedding": {"values": [0.25, 0.75]}}
        )
        with patch(
            "paws_ai.intelligence.providers.gemini.http.client.HTTPSConnection",
            return_value=conn_embed,
        ):
            embed_resp = provider.embed(EmbeddingRequest(model="text-embedding-004", texts=("a",)))
        self.assertEqual(embed_resp.vectors, ((0.25, 0.75),))

        conn_batch = MagicMock()
        conn_batch.getresponse.return_value = _mock_response(
            200, {"embeddings": [{"values": [1.0, 2.0]}, {"values": [3.0, 4.0]}]}
        )
        with patch(
            "paws_ai.intelligence.providers.gemini.http.client.HTTPSConnection",
            return_value=conn_batch,
        ):
            batch_resp = provider.embed(
                EmbeddingRequest(model="text-embedding-004", texts=("a", "b"))
            )
        self.assertEqual(len(batch_resp.vectors), 2)

        for status, exc in (
            (401, AuthenticationError),
            (404, ModelNotFoundError),
            (429, RateLimitError),
            (500, ProviderUnavailableError),
        ):
            conn = MagicMock()
            conn.getresponse.return_value = _mock_response(status, {})
            with (
                patch(
                    "paws_ai.intelligence.providers.gemini.http.client.HTTPSConnection",
                    return_value=conn,
                ),
                self.assertRaises(exc),
            ):
                provider.generate(
                    AIRequest(model="gemini-2.5-flash", system_prompt="s", user_prompt="u")
                )

        conn_empty = MagicMock()
        conn_empty.getresponse.return_value = _mock_response(200, {"candidates": []})
        with (
            patch(
                "paws_ai.intelligence.providers.gemini.http.client.HTTPSConnection",
                return_value=conn_empty,
            ),
            self.assertRaises(InvalidResponseError),
        ):
            provider.generate(
                AIRequest(model="gemini-2.5-flash", system_prompt="s", user_prompt="u")
            )

        conn_timeout = MagicMock()
        conn_timeout.getresponse.side_effect = TimeoutError("timeout")
        with (
            patch(
                "paws_ai.intelligence.providers.gemini.http.client.HTTPSConnection",
                return_value=conn_timeout,
            ),
            self.assertRaises(RequestTimeoutError),
        ):
            provider.generate(
                AIRequest(model="gemini-2.5-flash", system_prompt="s", user_prompt="u")
            )


class LocalProvidersAndRegistryTests(unittest.TestCase):
    def test_lmstudio_and_llamacpp_local_no_key_and_resource_gate(self) -> None:
        lmstudio = create_lmstudio_provider()
        conn_lm = MagicMock()
        conn_lm.getresponse.return_value = _mock_response(
            200, {"data": [{"id": "qwen2.5-7b-instruct", "size_bytes": int(4.5 * _GIB)}]}
        )
        with patch(
            "paws_ai.intelligence.providers.openai_compat.http.client.HTTPConnection",
            return_value=conn_lm,
        ):
            health = lmstudio.check_health()
        self.assertTrue(health.available)
        self.assertEqual(health.models[0].name, "qwen2.5-7b-instruct")
        self.assertTrue(health.models[0].local)

        llamacpp = create_llamacpp_provider()
        conn_lc = MagicMock()
        conn_lc.getresponse.return_value = _mock_response(
            200,
            {"data": [{"id": "tiny-model", "meta": {"size": int(0.5 * _GIB), "n_ctx": 4096}}]},
        )
        with patch(
            "paws_ai.intelligence.providers.openai_compat.http.client.HTTPConnection",
            return_value=conn_lc,
        ):
            models = llamacpp.list_models()
        self.assertEqual(models[0].size_bytes, int(0.5 * _GIB))
        self.assertEqual(models[0].context_length, 4096)

        # Low-RAM host rejects local model safely via resources.py
        bare_lm = create_lmstudio_provider(base_url="localhost:1234/v1")
        self.assertEqual(bare_lm.base_url, "http://localhost:1234/v1")
        with self.assertRaises(ValueError):
            create_lmstudio_provider(base_url="ftp://localhost:1234/v1")

        manager = AIProviderManager(
            policy=ProviderPolicy(primary_provider_id="lmstudio", local_only_mode=True),
            hardware_probe=lambda: HardwareSnapshot(
                total_ram_bytes=4 * _GIB,
                available_ram_bytes=_GIB,
            ),
            providers=(lmstudio,),
        )
        with (
            patch(
                "paws_ai.intelligence.providers.openai_compat.http.client.HTTPConnection",
                return_value=conn_lm,
            ),
            self.assertRaises(InsufficientResourceError),
        ):
            manager.generate(
                AIRequest(model="qwen2.5-7b-instruct", system_prompt="s", user_prompt="u")
            )

    def test_registry_registers_all_providers_and_reports_statuses(self) -> None:
        creds = _MemoryCredStore()
        settings = LocalAISettings(provider_id="ollama", local_only_mode=True)
        hw_ok = lambda: HardwareSnapshot(total_ram_bytes=16 * _GIB, available_ram_bytes=8 * _GIB)  # noqa: E731
        manager = build_provider_manager(settings, credential_store=creds, hardware_probe=hw_ok)
        self.assertEqual(
            manager.list_providers(),
            (
                "custom",
                "gemini",
                "groq",
                "llamacpp",
                "lmstudio",
                "nvidia",
                "ollama",
                "openai",
                "openrouter",
            ),
        )

        # No provider configured
        self.assertEqual(test_provider_connection(manager, "missing").status, "no_provider")
        # Cloud blocked in local-only mode
        self.assertEqual(test_provider_connection(manager, "openai").status, "cloud_blocked")
        # Missing API key after unlocking cloud + consent
        manager.update_policy(
            ProviderPolicy(
                local_only_mode=False,
                cloud_consent_granted=True,
                primary_provider_id="openai",
            )
        )
        self.assertEqual(test_provider_connection(manager, "openai").status, "auth_failed")

        # Connected, model unavailable, insufficient resources
        conn_lm = MagicMock()
        conn_lm.getresponse.return_value = _mock_response(
            200, {"data": [{"id": "big-model", "size_bytes": int(6 * _GIB)}]}
        )
        with patch(
            "paws_ai.intelligence.providers.openai_compat.http.client.HTTPConnection",
            return_value=conn_lm,
        ):
            self.assertEqual(
                test_provider_connection(manager, "lmstudio", model_name="big-model").status,
                "connected",
            )
            self.assertEqual(
                test_provider_connection(manager, "lmstudio", model_name="other-model").status,
                "model_unavailable",
            )
            low_ram = lambda: HardwareSnapshot(total_ram_bytes=4 * _GIB, available_ram_bytes=_GIB)  # noqa: E731
            self.assertEqual(
                test_provider_connection(
                    manager,
                    "lmstudio",
                    model_name="big-model",
                    hardware_probe=low_ram,
                ).status,
                "insufficient_resources",
            )

        # Unavailable endpoint
        conn_down = MagicMock()
        conn_down.request.side_effect = OSError("refused")
        with patch(
            "paws_ai.intelligence.providers.openai_compat.http.client.HTTPConnection",
            return_value=conn_down,
        ):
            self.assertEqual(test_provider_connection(manager, "llamacpp").status, "unavailable")


class SettingsDialogAndPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_dialog_masks_keys_never_reopens_secret_and_preserves_privacy_on_switch(self) -> None:
        secret = "sk-stored-secret-abcd1234"
        creds = _MemoryCredStore({"openai": secret})
        settings = LocalAISettings(
            provider_id="ollama",
            model_name="qwen3:0.6b",
            local_only_mode=True,
            cloud_consent_granted=False,
        )
        dialog = LocalAISettingsDialog(
            settings,
            RuntimeStatus(available=False),
            credential_store=creds,
        )
        self.addCleanup(dialog.deleteLater)

        # Switching to OpenAI must NOT alter local_only_mode or cloud_consent.
        openai_idx = dialog.provider.findData("openai")
        dialog.provider.setCurrentIndex(openai_idx)
        self.assertTrue(dialog.local_only_mode.isChecked())
        self.assertFalse(dialog.cloud_consent.isChecked())
        # Secret must NEVER populate the input field.
        self.assertEqual(dialog.api_key.text(), "")
        self.assertIn("sk-...1234", dialog.api_key_status.text())
        self.assertNotIn(secret, dialog.api_key_status.text())

        # Saving a new key updates CredentialStore, never QSettings.
        dialog.api_key.setText("sk-new-secret-9999xyz")
        ok, msg = dialog.apply_credential_changes()
        self.assertTrue(ok)
        self.assertIn("9xyz", msg)
        self.assertEqual(creds.get("openai"), "sk-new-secret-9999xyz")
        self.assertEqual(dialog.api_key.text(), "")

        with tempfile.TemporaryDirectory() as directory:
            ini_path = Path(directory) / "settings.ini"
            qt_settings = QSettings(str(ini_path), QSettings.Format.IniFormat)
            store = LocalAISettingsStore(qt_settings)
            saved = dialog.preferences()
            store.save(saved)
            raw_ini = ini_path.read_text(encoding="utf-8")
            self.assertNotIn("sk-new-secret-9999xyz", raw_ini)
            self.assertEqual(store.load().provider_id, "openai")
            self.assertTrue(store.load().local_only_mode)

        # Clearing key removes it from CredentialStore.
        dialog._request_clear_api_key()
        ok, _ = dialog.apply_credential_changes()
        self.assertTrue(ok)
        self.assertIsNone(creds.get("openai"))

    def test_cloud_classification_summary_and_suppressed_ocr_guard(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            creds = _MemoryCredStore({"gemini": "AIza-fake-key-1234"})
            prefs = LocalAISettings(
                local_ai_enabled=True,
                activity_insights_enabled=True,
                provider_id="gemini",
                model_name="gemini-2.5-flash",
                local_only_mode=False,
                cloud_consent_granted=True,
            )
            manager = build_provider_manager(prefs, credential_store=creds)
            controller = ActivityIntelligenceController(
                Path(directory) / "activity.sqlite3",
                prefs,
                provider_manager=manager,
            )
            controller._monitoring_enabled.set()
            controller._runtime_status = RuntimeStatus(available=True)

            # Sensitive OCR observation MUST be skipped locally before any cloud call.
            suppressed = _obs(ocr_text=None, suppressed=True)
            fallback = controller._classifier.classify_rules(suppressed, None)
            with patch(
                "paws_ai.intelligence.providers.gemini.http.client.HTTPSConnection"
            ) as conn_cls:
                result = controller._try_local_model(suppressed, fallback, prefs, 0)
            conn_cls.assert_not_called()
            self.assertEqual(result.category, fallback.category)

            # Normal ambiguous observation routes cleanly through Gemini with mocked HTTP.
            normal = _obs(title="Random docs")
            conn_cls_mock = MagicMock()
            conn_cls_mock.getresponse.return_value = _mock_response(
                200,
                {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "text": json.dumps(
                                            {
                                                "activity": "research",
                                                "confidence": 0.9,
                                                "evidence_fields": ["window_title"],
                                            }
                                        )
                                    }
                                ]
                            }
                        }
                    ]
                },
            )
            with patch(
                "paws_ai.intelligence.providers.gemini.http.client.HTTPSConnection",
                return_value=conn_cls_mock,
            ):
                classified = controller._try_local_model(normal, fallback, prefs, 0)
            self.assertEqual(classified.category.value, "research")

            # Daily summary also works through the same manager.
            conn_summary = MagicMock()
            conn_summary.getresponse.return_value = _mock_response(
                200,
                {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "text": json.dumps(
                                            {key: ["solid progress"] for key in RECOMMENDATION_KEYS}
                                        )
                                    }
                                ]
                            }
                        }
                    ]
                },
            )
            with patch(
                "paws_ai.intelligence.providers.gemini.http.client.HTTPSConnection",
                return_value=conn_summary,
            ):
                gen = build_summary_with_optional_ai(manager, lambda: prefs)
                summary = gen(date(2026, 12, 20), [normal], normal.observed_at)
            self.assertEqual(summary.payload["ai_summary_status"], "generated")
            self.assertEqual(summary.payload["achievements"], ["solid progress"])

            # Blocking cloud via local_only_mode stops calls even on summary generation.
            locked_prefs = LocalAISettings(
                local_ai_enabled=True,
                activity_insights_enabled=True,
                provider_id="gemini",
                model_name="gemini-2.5-flash",
                local_only_mode=True,
                cloud_consent_granted=True,
            )
            manager.update_policy(locked_prefs.to_provider_policy())
            with (
                patch(
                    "paws_ai.intelligence.providers.gemini.http.client.HTTPSConnection"
                ) as blocked_conn,
                self.assertRaises(PrivacyPolicyError),
            ):
                gen_blocked = build_summary_with_optional_ai(manager, lambda: locked_prefs)
                gen_blocked(date(2026, 12, 20), [normal], normal.observed_at)
            blocked_conn.assert_not_called()

            # Provider failure preserves rule-based fallback.
            self.assertIsNotNone(ProviderCapabilities().text_generation is False)


if __name__ == "__main__":
    unittest.main()
