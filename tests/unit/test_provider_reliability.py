"""Tests for provider reliability, circuit breaker, retry backoff, Ollama & NIM hardening."""

from __future__ import annotations

import http.client
import json
import tempfile
import threading
import time
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

from paws_ai.intelligence.providers.base import (
    AIRequest,
    AIResponse,
    AuthenticationError,
    ModelInfo,
    ProviderCapabilities,
    ProviderHealth,
    ProviderUnavailableError,
    RateLimitError,
)
from paws_ai.intelligence.providers.manager import AIProviderManager, ProviderPolicy
from paws_ai.intelligence.providers.ollama import OllamaProvider
from paws_ai.intelligence.providers.openai_compat import (
    DEFAULT_NVIDIA_BASE_URL,
    create_nvidia_provider,
)
from paws_ai.intelligence.providers.reliability import (
    BANNER_AI_RESTORED,
    BANNER_AI_UNAVAILABLE,
    ProviderReliabilityTracker,
    retry_with_backoff,
)
from paws_ai.intelligence.providers.resources import HardwareSnapshot
from paws_ai.intelligence.service import ActivityIntelligenceController
from paws_ai.intelligence.settings import LocalAISettings
from paws_ai.monitoring.models import ActivityObservation


def _mock_resp(status: int, body: dict[str, object], headers: dict[str, str] | None = None):
    raw = json.dumps(body).encode("utf-8")
    resp = MagicMock()
    resp.status = status
    resp.read.return_value = raw
    hdrs = headers or {}
    resp.getheader.side_effect = lambda name, default=None: hdrs.get(name, default)
    return resp


class ReliabilityTrackerTests(unittest.TestCase):
    def test_circuit_breaker_opens_half_opens_and_recovers_with_banners(self) -> None:
        clock = [100.0]
        tracker = ProviderReliabilityTracker(
            failure_threshold=3,
            cooldown_seconds=60.0,
            monotonic=lambda: clock[0],
        )
        self.assertTrue(tracker.allow_request("ollama")[0])

        s1 = tracker.record_failure("ollama", reason="timeout 1", transient=True)
        self.assertEqual(s1.connection_state, "degraded")
        self.assertEqual(s1.banner_message, BANNER_AI_UNAVAILABLE)

        tracker.record_failure("ollama", reason="timeout 2", transient=True)
        s3 = tracker.record_failure("ollama", reason="timeout 3", transient=True)
        self.assertEqual(s3.connection_state, "circuit_open")
        allowed, reason = tracker.allow_request("ollama")
        self.assertFalse(allowed)
        self.assertIn(BANNER_AI_UNAVAILABLE, reason)

        # Advance past cooldown -> half-open probe allowed.
        clock[0] = 161.0
        allowed_after, _ = tracker.allow_request("ollama")
        self.assertTrue(allowed_after)
        self.assertEqual(tracker.state("ollama").connection_state, "degraded")

        # Probe succeeds -> restored banner emitted.
        recovered = tracker.record_success("ollama", model_name="qwen3:0.6b")
        self.assertEqual(recovered.connection_state, "connected")
        self.assertEqual(recovered.consecutive_failures, 0)
        self.assertEqual(recovered.banner_message, BANNER_AI_RESTORED)
        self.assertTrue(recovered.last_success_at)

    def test_retry_with_backoff_retries_transient_only(self) -> None:
        sleeps: list[float] = []
        attempts = [0]

        def flaky() -> str:
            attempts[0] += 1
            if attempts[0] < 3:
                raise RateLimitError("busy", provider_id="nvidia", retry_after_seconds=0.5)
            return "ok"

        result = retry_with_backoff(
            flaky,
            max_retries=2,
            base_delay_seconds=0.2,
            max_delay_seconds=2.0,
            sleep=sleeps.append,
        )
        self.assertEqual(result, "ok")
        self.assertEqual(attempts[0], 3)
        self.assertEqual(sleeps, [0.5, 0.5])

        non_retry_attempts = [0]

        def bad_auth() -> str:
            non_retry_attempts[0] += 1
            raise AuthenticationError("bad key", provider_id="nvidia")

        with self.assertRaises(AuthenticationError):
            retry_with_backoff(bad_auth, max_retries=3, sleep=sleeps.append)
        self.assertEqual(non_retry_attempts[0], 1)


class OllamaHardeningTests(unittest.TestCase):
    def test_ps_failure_does_not_mark_ollama_disconnected(self) -> None:
        provider = OllamaProvider(base_url="http://127.0.0.1:11434")

        def fake_req(method: str, path: str, payload=None, *, timeout: float, request_guard=None):
            del method, payload, timeout, request_guard
            if path == "/api/version":
                return {"version": "0.33.3"}
            if path == "/api/tags":
                return {"models": [{"name": "qwen3:0.6b", "size": 522653767}]}
            raise TimeoutError("ps timed out")

        with patch.object(provider, "_request_json", side_effect=fake_req):
            # Simulate _request_json raising OllamaTimeoutError for /api/ps
            from paws_ai.intelligence.providers.ollama import OllamaTimeoutError

            def fake_req2(
                method: str, path: str, payload=None, *, timeout: float, request_guard=None
            ):
                del method, payload, timeout, request_guard
                if path == "/api/version":
                    return {"version": "0.33.3"}
                if path == "/api/tags":
                    return {"models": [{"name": "qwen3:0.6b", "size": 522653767}]}
                raise OllamaTimeoutError("ps slow")

            with patch.object(provider, "_request_json", side_effect=fake_req2):
                status = provider.check_runtime()
        self.assertTrue(status.available)
        self.assertEqual(status.version, "0.33.3")
        self.assertEqual([m.name for m in status.models], ["qwen3:0.6b"])
        self.assertEqual(status.loaded_models, ())

    def test_strips_think_blocks_from_json_response(self) -> None:
        provider = OllamaProvider(base_url="http://127.0.0.1:11434")
        fake_resp = {
            "message": {
                "content": (
                    "<think>Considering signals...</think>\n"
                    '{"activity":"learning","confidence":0.9,"evidence_fields":["window_title"]}'
                )
            }
        }
        with patch.object(provider, "_request_json", return_value=fake_resp):
            res = provider.generate(
                AIRequest(
                    model="qwen3:0.6b",
                    system_prompt="s",
                    user_prompt="u",
                    response_format="json",
                )
            )
        assert res.parsed_json is not None
        self.assertEqual(res.parsed_json["activity"], "learning")

    def test_connection_reset_is_retryable_unavailable(self) -> None:
        provider = OllamaProvider(base_url="http://127.0.0.1:11434")
        conn = MagicMock()
        conn.getresponse.side_effect = http.client.RemoteDisconnected("reset")
        with (
            patch(
                "paws_ai.intelligence.providers.ollama.http.client.HTTPConnection",
                return_value=conn,
            ),
            self.assertRaises(ProviderUnavailableError) as ctx,
        ):
            provider.generate(AIRequest(model="qwen3:0.6b", system_prompt="s", user_prompt="u"))
        self.assertTrue(ctx.exception.retryable)


class NvidiaHardeningTests(unittest.TestCase):
    def test_nvidia_base_url_401_403_429_and_422_fallback(self) -> None:
        secret = "nvapi-SUPER-SECRET-KEY-987654321"
        provider = create_nvidia_provider(api_key=secret)
        self.assertEqual(provider.base_url, DEFAULT_NVIDIA_BASE_URL)

        # 401 -> AuthenticationError without leaking key
        conn_401 = MagicMock()
        conn_401.getresponse.return_value = _mock_resp(401, {"error": "unauthorized"})
        with (
            patch(
                "paws_ai.intelligence.providers.openai_compat.http.client.HTTPSConnection",
                return_value=conn_401,
            ),
            self.assertRaises(AuthenticationError) as ctx,
        ):
            provider.generate(AIRequest(model="m", system_prompt="s", user_prompt="u"))
        self.assertNotIn(secret, str(ctx.exception))
        self.assertIn("Verify your API key", str(ctx.exception))

        # 403 -> AuthenticationError with permission guidance
        conn_403 = MagicMock()
        conn_403.getresponse.return_value = _mock_resp(403, {"error": "forbidden"})
        with (
            patch(
                "paws_ai.intelligence.providers.openai_compat.http.client.HTTPSConnection",
                return_value=conn_403,
            ),
            self.assertRaises(AuthenticationError) as ctx403,
        ):
            provider.generate(AIRequest(model="m", system_prompt="s", user_prompt="u"))
        self.assertIn("permissions", str(ctx403.exception))
        self.assertNotIn(secret, str(ctx403.exception))

        # 429 -> RateLimitError with Retry-After
        conn_429 = MagicMock()
        conn_429.getresponse.return_value = _mock_resp(
            429, {"error": "rate limit"}, headers={"Retry-After": "1.5"}
        )
        with (
            patch(
                "paws_ai.intelligence.providers.openai_compat.http.client.HTTPSConnection",
                return_value=conn_429,
            ),
            self.assertRaises(RateLimitError) as ctx429,
        ):
            provider.generate(AIRequest(model="m", system_prompt="s", user_prompt="u"))
        self.assertEqual(ctx429.exception.retry_after_seconds, 1.5)

        # 422 on response_format retries without response_format and strips <think>
        conn_422 = MagicMock()
        conn_422.getresponse.side_effect = [
            _mock_resp(422, {"detail": "response_format unsupported"}),
            _mock_resp(
                200,
                {
                    "choices": [
                        {
                            "message": {
                                "content": (
                                    "<think>thinking</think>\nResult: "
                                    '{"activity":"research","confidence":0.9,"evidence_fields":["window_title"]}'
                                )
                            }
                        }
                    ]
                },
            ),
        ]
        with patch(
            "paws_ai.intelligence.providers.openai_compat.http.client.HTTPSConnection",
            return_value=conn_422,
        ):
            res = provider.generate(
                AIRequest(
                    model="meta/llama-3.3-70b-instruct",
                    system_prompt="s",
                    user_prompt="u",
                    response_format="json",
                )
            )
        assert res.parsed_json is not None
        self.assertEqual(res.parsed_json["activity"], "research")


class ManagerAndCacheTests(unittest.TestCase):
    def test_concurrent_identical_requests_deduplicate_single_provider_call(self) -> None:
        calls = [0]
        lock = threading.Lock()
        entered = threading.Event()
        release = threading.Event()

        class _SlowLocal:
            provider_id = "slow"
            capabilities = ProviderCapabilities(
                text_generation=True,
                structured_json=True,
                local_execution=True,
                requires_api_key=False,
            )

            def check_health(self, *, timeout_seconds: float | None = None) -> ProviderHealth:
                del timeout_seconds
                return ProviderHealth(provider_id="slow", available=True)

            def list_models(self, *, timeout_seconds: float | None = None) -> tuple[ModelInfo, ...]:
                del timeout_seconds
                return (ModelInfo(name="m", size_bytes=100, local=True),)

            def generate(self, request: AIRequest, *, request_guard=None) -> AIResponse:
                del request, request_guard
                with lock:
                    calls[0] += 1
                entered.set()
                release.wait(timeout=2.0)
                return AIResponse(
                    text="ok",
                    parsed_json=None,
                    provider_id="slow",
                    model="m",
                    latency_seconds=0.05,
                )

            def embed(self, request):
                raise NotImplementedError

            def cancel_current_request(self) -> None:
                pass

        mgr = AIProviderManager(
            policy=ProviderPolicy(primary_provider_id="slow", local_only_mode=True),
            hardware_probe=lambda: HardwareSnapshot(
                total_ram_bytes=16 * 1024**3,
                available_ram_bytes=8 * 1024**3,
            ),
            providers=(_SlowLocal(),),
            max_retries=0,
        )
        req = AIRequest(model="m", system_prompt="s", user_prompt="same")
        mi = ModelInfo(name="m", size_bytes=100, local=True)
        out: list[str] = []
        t1 = threading.Thread(target=lambda: out.append(mgr.generate(req, model_info=mi).text))
        t2 = threading.Thread(target=lambda: out.append(mgr.generate(req, model_info=mi).text))
        t1.start()
        self.assertTrue(entered.wait(timeout=2.0))
        t2.start()
        time.sleep(0.05)
        release.set()
        t1.join(timeout=2.0)
        t2.join(timeout=2.0)
        self.assertEqual(out, ["ok", "ok"])
        self.assertEqual(calls[0], 1)

    def test_transient_skip_does_not_poison_classification_cache(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "cache.sqlite3"
            provider = MagicMock()
            ctrl = ActivityIntelligenceController(
                db,
                LocalAISettings(
                    local_ai_enabled=True,
                    model_name="qwen3:0.6b",
                    inference_interval_seconds=60,
                ),
                provider=provider,
                memory_probe=lambda: 8 * 1024**3,
            )
            obs = ActivityObservation(
                observed_at=datetime(2026, 12, 20, 10, 0, tzinfo=UTC),
                application="mystery.exe",
                process_name="mystery.exe",
                window_title="Session 1",
                ocr_text="some ambiguous text",
                duration_seconds=30.0,
            )
            # Mark rate-limited so _try_local_model returns UNKNOWN fallback transiently.
            ctrl._next_inference_at = time.monotonic() + 60.0
            ctrl._store.initialize()
            obs_id = ctrl._store.add_observation(obs)
            ctrl._monitoring_enabled.set()
            ctrl._process_observation(obs_id, obs)
            self.assertEqual(ctrl.inference_status.state, "rate_limited")
            fp = ctrl._fingerprint(obs)
            self.assertIsNone(ctrl._get_cached(fp))


if __name__ == "__main__":
    unittest.main()
