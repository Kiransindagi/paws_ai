# PAWS AI — Day 2 / Part 4 Cloud and Local AI Provider Adapters Report

**Date:** 2026-12-20  
**Status:** Complete — all provider, adapter, settings, Ollama, live summary, JS, Ruff, startup, and monitoring/OCR tests green.  
**Git checkpoint before Part 4:** `01ef0d3` (`Checkpoint: Day 2 Part 3 universal AI provider core and Ollama refactor`).

---

## 1. Implemented Providers & Capabilities

All adapters implement the unified `AIProvider` Protocol (`src/paws_ai/intelligence/providers/base.py`) using Python stdlib `http.client` (`HTTPSConnection` for `https://`, `HTTPConnection` for `http://`) with zero new third-party SDK dependencies.

| Provider ID | Adapter Module | Default Base URL | Mode | Auth | Text | JSON | Embed | Model List | Delete |
|---|---|---|---|---|---|---|---|---|---|
| `ollama` | `providers/ollama.py` (`OllamaProvider`) | `http://127.0.0.1:11434` | Local | None | Yes | Yes | Yes (`/api/embed`) | Yes | Yes |
| `lmstudio` | `providers/openai_compat.py` (factory) | `http://127.0.0.1:1234/v1` | Local | Optional | Yes | Yes (`json_object` + fallback) | Yes | Yes | No |
| `llamacpp` | `providers/openai_compat.py` (factory) | `http://127.0.0.1:8080/v1` | Local | Optional | Yes | Yes (`json_object` + fallback) | No (server-flag dependent) | Yes (`meta.size` supported) | No |
| `custom` | `providers/openai_compat.py` (factory) | `http://127.0.0.1:8000/v1` | Configurable (default Local) | Optional / Required if cloud | Yes | Yes (`json_object` + fallback) | No (configurable) | Yes | No |
| `openai` | `providers/openai_compat.py` (factory) | `https://api.openai.com/v1` | Cloud | Bearer key | Yes | Yes | Yes | Yes | No |
| `nvidia` | `providers/openai_compat.py` (factory) | `https://integrate.api.nvidia.com/v1` | Cloud | Bearer key | Yes | Yes (`json_object` + fallback) | Yes | Yes | No |
| `gemini` | `providers/gemini.py` (`GeminiProvider`) | `https://generativelanguage.googleapis.com/v1beta` | Cloud | `x-goog-api-key` header | Yes | Yes (`responseMimeType`) | Yes (`embedContent` / `batchEmbedContents`) | Yes | No |

### Endpoint Compatibility & Graceful Degradation
- **OpenAI-compatible (`openai_compat.py`):**
  - Joins base URLs cleanly (auto-appends `/v1` if omitted).
  - Supports string and multi-part `[{"type": "text", "text": ...}]` completion responses.
  - Sends `response_format={"type": "json_object"}` for JSON mode; if an endpoint returns HTTP `400`/`422` rejecting `response_format`, retries **once** without it and strictly validates the returned JSON (stripping optional markdown code fences only if raw `json.loads` fails).
  - Parses optional `size` / `size_bytes` / `meta.size` and `context_length` / `meta.n_ctx` from `/models`.
  - Extracts `prompt_tokens`, `completion_tokens`, `total_tokens` into `TokenUsage`.
  - Maps HTTP 401/403 → `AuthenticationError`, 404 → `ModelNotFoundError`, 429 → `RateLimitError` (parses numeric `Retry-After`), 400/422 → `InvalidResponseError`, 5xx/`OSError` → `ProviderUnavailableError`, `TimeoutError` → `RequestTimeoutError`.
- **Google Gemini (`gemini.py`):**
  - Sends API key strictly via the `x-goog-api-key` HTTP header (never in query parameters).
  - Uses `systemInstruction`, `contents`, and `generationConfig.responseMimeType = "application/json"`.
  - Extracts `usageMetadata` (`promptTokenCount`, `candidatesTokenCount`, `totalTokenCount`).
  - Strips leading `models/` prefix from `list_models()` and parses `inputTokenLimit`.

---

## 2. Provider Registration & Configuration

Added `src/paws_ai/intelligence/providers/registry.py`:
- `ProviderConfig` frozen dataclass (provider ID, type, display name, base URL, default model, credential reference, enabled flag, local flag, capabilities).
- `BUILTIN_PROVIDER_CONFIGS` for all 7 built-in providers.
- `build_provider_manager()` and `register_builtin_providers()` wired into `src/paws_ai/app/bootstrap.py` and `ActivityIntelligenceController.update_preferences()`.
- `test_provider_connection()` returning normalized `ProviderStatusReport` (`connected`, `unavailable`, `auth_failed`, `model_unavailable`, `insufficient_resources`, `cloud_blocked`, `no_provider`). Marked `__test__ = False` so pytest never collects it as a test fixture.
- Non-secret endpoint env vars added to `src/paws_ai/core/config.py`, `src/paws_ai/intelligence/settings.py`, `src/paws_ai/intelligence/settings_store.py`, and `.env.example`:
  - `PAWS_OLLAMA_BASE_URL`
  - `PAWS_LMSTUDIO_BASE_URL`
  - `PAWS_LLAMACPP_BASE_URL`
  - `PAWS_CUSTOM_AI_BASE_URL`

---

## 3. Authentication, Credentials & Privacy Enforcement

- Default remains **`local_only_mode = True`**, **`cloud_consent_granted = False`**, **`allow_local_to_cloud_fallback = False`**.
- **Privacy enforced strictly inside `AIProviderManager`:**
  - Cloud providers are physically blocked in local-only mode or without explicit cloud consent across `generate()`, `embed()`, `check_health()`, and `test_provider_connection()`.
  - No silent local-to-cloud fallback.
  - Sensitive OCR frames (`ocr_suppressed_sensitive=True`) and idle frames are skipped before any provider call.
  - Screenshots are never transmitted.
- **Credential security:**
  - Secrets are stored exclusively via `CredentialStore` (`EnvCredentialStore` → `WindowsCredentialStore` DPAPI).
  - API keys never appear in `QSettings`, SQLite, URLs, logs, `repr()`, or exception messages.
  - Reopening `LocalAISettingsDialog` always leaves the password input blank and displays only masked status (`sk-...1234`).

---

## 4. Settings Dialog Integration (No Dashboard Redesign)

Updated `src/paws_ai/intelligence/settings_dialog.py`:
- Preserves all existing constructor signatures, widget attributes, and `LocalAISettingsTests` contracts.
- Added controls for primary provider, editable model selector, local/custom endpoint URL, password-masked API key input + `Clear` button + masked key status, `local_only_mode` checkbox, `cloud_consent` checkbox, fallback provider/model, and `Test connection` button + status label.
- Switching providers **never** silently alters `local_only_mode` or `cloud_consent`.
- `apply_credential_changes()` writes or deletes keys strictly via `CredentialStore`.

---

## 5. Local Hardware Requirements & Limitations

- No automatic model downloads or large-model loading.
- Local inference always runs through `resources.assess_local_model_suitability()` (dynamic RAM + optional `nvidia-smi` VRAM probe, `1.0 GiB` OS reserve).
- On 4 GB RAM PCs without GPU (or when free RAM is too low), PAWS AI stays fully functional using rule-based classification and deterministic analytics.
- **Known limitation:** Local OpenAI-compatible servers (LM Studio / llama.cpp) do not always report model byte sizes on `/v1/models`. Per the safety contract in `resources.py`, models without reported byte sizes are conservatively rejected (`unknown_model_size` / `insufficient_resources`) rather than blindly loaded.

---

## 6. Validation Results (Exact Counts — No Skips Counted as Passes)

| Check | Result | Notes |
|---|---|---|
| Provider core & adapter tests (`test_provider_core.py`, `test_provider_adapters.py`) | **33 passed, 0 failed** | `1.39 s` (after fixing `test_provider_connection.__test__ = False` and `_monitoring_enabled.set()` in test) |
| Full offline Python suite (`pytest -q -p no:cacheprovider -o addopts="" --tb=short`) | Initial run: **295 passed, 2 skipped, 2 failed, 1 error** (17 subtests) | 1 error + 1 failure were the 2 new-test issues above (re-verified **`33/33`**). The remaining 1 failure is `PetWidgetTests::test_character_asset_has_transparent_background_and_opaque_subject` because `assets/monkey/monkey_idle.png` was deleted externally prior to Part 4 (left untouched). Skips (`LiveOllamaSummaryTests`, `LiveSubprocessPaddleOCRTests`) not counted as passes. |
| Live Ollama integration (`tests/integration/test_ai_summary.py`) | **9 passed, 0 failed** | `40.56 s` against live Ollama `0.33.3` |
| OCR & monitoring regressions (`test_ocr_worker.py`, `test_monitoring.py`, `test_monitoring_ui.py`) | **54 passed, 0 failed** | `29.41 s` |
| JS renderer tests (`node --test`) | **5 passed, 0 failed** | `232 ms` |
| Ruff check on all Part 4 files | **All checks passed!** (0 errors) | Clean across `providers/`, `config.py`, `settings*.py`, `service.py`, `bootstrap.py`, `test_provider_adapters.py` |
| App startup & shutdown smoke test | **`rc=0`** | Offscreen + `QTWEBENGINE_DISABLE_SANDBOX=1` |
| Live user DB (`%LOCALAPPDATA%\PAWS AI\activity.sqlite3`, read-only) | **Unchanged** | `user_version=2`, `38` observations, `2` summaries (`2026-12-10`: `13`, `2026-12-17`: `11`) |

---

## 7. Scope Note & Next Step

Per Part 4 boundaries, **no** semantic memory/embeddings storage, dashboard visual redesign, new monitoring features, DB schema changes, automatic model downloads, or automatic cloud fallback were implemented. Ready for user review before dashboard consolidation/redesign or semantic memory.
