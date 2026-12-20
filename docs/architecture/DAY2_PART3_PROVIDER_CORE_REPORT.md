# PAWS AI — Day 2 / Part 3 Provider Core Report

**Date:** 2026-12-20  
**Status:** Complete — zero regressions, ready for review before cloud/local adapter implementations.  
**Git checkpoint before Part 3:** `ac8cd56` (`Checkpoint: Day 2 Part 2 src/ package migration and packaging`, on top of Day 1 checkpoint `2dd5dd7`).

---

## 1. Objective & Scope

Built the provider-independent core foundation for PAWS AI so future cloud and local LLM adapters share one typed contract, centralized hardware resource assessment, OS-backed credential storage, and manager-enforced privacy controls.

**Implemented in Part 3:**
- `src/paws_ai/intelligence/providers/base.py` — `AIProvider` Protocol, unified request/response/capability/health/embedding dataclasses, `is_ai_provider()`, normalized error hierarchy.
- `src/paws_ai/intelligence/providers/resources.py` — dynamic RAM + optional GPU VRAM detection (`GlobalMemoryStatusEx` + safe `nvidia-smi` probe), KV-cache + competing-process safety reserve estimation, `assess_local_model_suitability()`.
- `src/paws_ai/core/credentials.py` — `CredentialStore` Protocol, `WindowsCredentialStore` (Win32 `advapi32` DPAPI-encrypted generic credentials, safe non-Windows import, zero plaintext disk fallback), `EnvCredentialStore` (`PAWS_<PROVIDER>_API_KEY`), `ChainedCredentialStore`, `mask_credential()`.
- `src/paws_ai/intelligence/providers/manager.py` — `ProviderPolicy` and `AIProviderManager` enforcing privacy gates, capability validation, resource checks, health checks, request routing, timeout/cancellation, and explicit fallback policy.
- `src/paws_ai/intelligence/providers/ollama.py` — refactored `OllamaProvider` implementing `AIProvider` with full backwards compatibility (`LocalAIProvider = OllamaProvider`, `LocalAIError(AIProviderError)`, `InferenceCancelled`, `chat_json()`, `check_runtime()`, `delete_model()`, configurable `host`/`port`/`base_url`, `/api/embed` support).
- `src/paws_ai/intelligence/providers/__init__.py` — clean public exports.
- Config & caller integration: `src/paws_ai/core/config.py`, `src/paws_ai/intelligence/settings.py`, `src/paws_ai/intelligence/settings_store.py`, `src/paws_ai/intelligence/settings_dialog.py`, `src/paws_ai/dashboard/window.py` (`dataclasses.replace`), `src/paws_ai/intelligence/service.py`, `src/paws_ai/intelligence/summaries/builder.py`, `src/paws_ai/app/bootstrap.py`, and `.env.example`.

**Explicitly excluded (deferred per Part 3 boundaries):**
- OpenAI, Google Gemini, NVIDIA NIM, LM Studio, and llama.cpp adapters.
- Dashboard visual redesign.
- Semantic memory / embedding pipeline integration.
- New monitoring, classification, or database schema features.

---

## 2. Privacy Enforcement (Inside `AIProviderManager`)

Default policy:
```python
ProviderPolicy(
    local_only_mode=True,
    cloud_consent_granted=False,
    primary_provider_id="ollama",
    primary_model="qwen3:8b",
    fallback_provider_id=None,
    fallback_model="",
    allow_local_to_cloud_fallback=False,
)
```

Enforced inside `AIProviderManager.validate_provider_access()` — not only in the UI:
1. **`local_only_mode=True`** blocks every provider with `capabilities.local_execution=False` (`PrivacyPolicyError`) for both `generate()`, `embed()`, and `check_health()` (zero outbound network calls).
2. **Cloud providers** require `cloud_consent_granted=True` even when `local_only_mode=False`.
3. **No silent local-to-cloud fallback:** fallback from a local provider to a cloud provider is blocked unless `local_only_mode=False`, `cloud_consent_granted=True`, AND `allow_local_to_cloud_fallback=True` are all set explicitly.
4. **Missing or unreadable API credentials** raise `AuthenticationError` without exposing secrets.
5. **Provider failures** never crash monitoring or destroy deterministic analytics; rule-based classification remains active.

---

## 3. Resource-Aware Local Inference

`assess_local_model_suitability()` evaluates every local model dynamically against live host memory:
- `required_ram = model_size_bytes + estimated_kv_cache(num_ctx) + safety_reserve (1.0 GiB)`.
- Optional NVIDIA VRAM detection (`nvidia-smi`, `1.5 s` timeout, fails softly when absent or non-Windows).
- GPU path is approved only when free VRAM fits `model_size_bytes + kv_bytes + 256 MiB` AND host free RAM still covers the OS safety reserve (`1.0 GiB`).
- Unknown model sizes (`None` or `<= 0`), missing models, or unavailable RAM metrics are safely rejected with explicit reason codes (`no_model`, `unknown_model_size`, `hardware_unavailable`, `insufficient_memory`).
- On low-resource PCs (including 4 GB RAM, no GPU), PAWS AI stays fully operational using rule-based classification and deterministic analytics without loading or downloading any local model.

---

## 4. Credentials & Configuration

- Non-secret settings live in `Settings` (`PAWS_AI_PROVIDER`, `PAWS_AI_FALLBACK_PROVIDER`, `PAWS_AI_FALLBACK_MODEL`, `PAWS_LOCAL_ONLY`, `PAWS_CLOUD_CONSENT`, `PAWS_OLLAMA_BASE_URL`), `LocalAISettings`, and `LocalAISettingsStore` (`QSettings` under `intelligence/...`).
- Secrets are stored **only** via `CredentialStore` (`ChainedCredentialStore(EnvCredentialStore(), WindowsCredentialStore())`).
- Zero plaintext API keys are written to SQLite, `QSettings`, `.env.example`, or logs.
- On non-Windows platforms or if Win32 Credential Manager fails, `WindowsCredentialStore` raises `CredentialStoreError` explicitly with zero insecure fallback.
- `LocalAISettingsDialog.preferences()` and `DashboardWindow._save_ai_settings()` use `dataclasses.replace(...)` so existing UIs preserve new provider policy fields without altering visual layouts.

---

## 5. Backwards Compatibility with Existing Ollama Callers

- `LocalAIProvider` is aliased to `OllamaProvider`.
- All Ollama normalized errors inherit from both the normalized `AIProviderError` subclass and `LocalAIError` (`InferenceCancelled`, `OllamaTimeoutError`, `OllamaUnavailableError`, `OllamaModelNotFoundError`, `OllamaInvalidResponseError`).
- `http.client.HTTPConnection` remains directly patchable at `paws_ai.intelligence.providers.ollama.http.client.HTTPConnection`.
- `is_ai_provider()` inspects `type(obj)` rather than `isinstance()` so `MagicMock` objects in existing unit tests are never misclassified as `AIProvider` implementations.
- `build_summary_with_optional_ai()` seamlessly supports `AIProviderManager`, `AIProvider`, and legacy `.chat_json(...)` mocks.

---

## 6. Validation Results (Exact Counts — No Skips Counted as Passes)

| Check | Result | Notes |
|---|---|---|
| Full offline Python test suite (`pytest -q -p no:cacheprovider -o addopts="" --tb=short`) | **287 passed, 2 skipped, 0 failed** (17 subtests passed) | `135.05 s`; +23 new Part 3 tests over Part 2 baseline (`264`). Skips: `LiveOllamaSummaryTests`, `LiveSubprocessPaddleOCRTests`. |
| Live Ollama integration (`tests/integration/test_ai_summary.py`) | **9 passed, 0 failed** | `36.22 s` against live local Ollama `0.33.3` |
| JavaScript renderer tests (`node --test`) | **5 passed, 0 failed** | `238 ms` |
| Ruff check on all new & modified Part 3 files | **All checks passed!** (0 errors) | `providers/`, `credentials.py`, `config.py`, `settings*.py`, `service.py`, `builder.py`, `bootstrap.py`, `test_provider_core.py` |
| App startup & shutdown smoke test (`paws_ai.app.main()`) | **`rc=0`** | Offscreen + `QTWEBENGINE_DISABLE_SANDBOX=1`; monitoring disabled by default, clean worker shutdown |
| Live user DB check (`%LOCALAPPDATA%\PAWS AI\activity.sqlite3`, read-only) | **Unchanged** | `user_version=2`, `38` observations, `2` summaries (`2026-12-10`: `13`, `2026-12-17`: `11`) |

*(See terminal output of OCR/monitoring regression rerun recorded in final response.)*

---

## 7. Next Recommended Step

After user review and approval, commit Part 3 as a checkpoint and proceed to Day 2 / Part 4:
- Implement concrete adapters behind `AIProvider`:
  - Shared `OpenAICompatibleAdapter` covering OpenAI, NVIDIA NIM, LM Studio, llama.cpp server, and custom endpoints.
  - Dedicated `GeminiProvider` adapter.
- Add provider contract test suite executed uniformly against every adapter.
- Add UI controls in settings dialog / dashboard Privacy page for provider selection, masked API key entry (via `CredentialStore`), local-only toggle, and explicit one-time cloud consent dialog.
