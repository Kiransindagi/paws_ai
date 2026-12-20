# PAWS AI — Universal AI Provider Architecture Design

**Date:** 2026-12-20  
**Phase:** Day 2 / Part 1 (Design Specification — no provider code written yet)  
**Goal:** Replace the hardcoded Ollama-only `LocalAIProvider` with a provider-independent, capability-negotiated, resource-aware, privacy-first architecture supporting both **cloud API-key providers** and **local LLM runtimes** on Windows PCs from **4 GB RAM (no GPU)** to **32 GB+ workstations**.

---

## 1. High-Level Architecture

```text
                PAWS AI Application
                         |
                 AIProviderManager
     (routing · privacy gate · resource gate · fallback)
                         |
                 AIProvider Protocol
                         |
        +----------------+----------------+
        |                |                |
      Cloud            Local           Custom
        |                |                |
    OpenAI           Ollama        OpenAI-compatible
    Gemini           LM Studio     custom endpoint
    NVIDIA NIM       llama.cpp
        |
        v
   Unified Response (AIResponse / EmbeddingResponse / ProviderHealth)
        |
 Classification · Summaries · Insights · Future Semantic Memory
        |
  (Always-on deterministic fallback: rule classifier + AnalyticsEngine)
```

---

## 2. Protocol vs. Abstract Base Class

**Decision: `typing.Protocol` for `AIProvider` + a shared internal `OpenAICompatibleAdapter` helper class.**

- Matches the repository's existing convention (`WindowProvider`, `IdleDetector`, `ScreenCapture`, `ScreenChangeDetector`, `OCRRecognizer` in `monitoring/`).
- Avoids inheritance coupling so unit-test fakes and future third-party adapters stay minimal.
- OpenAI, NVIDIA NIM, LM Studio, llama.cpp server, and generic custom endpoints all share the `/v1/chat/completions`, `/v1/models`, and `/v1/embeddings` schema — implementing one shared `OpenAICompatibleAdapter` eliminates 5× duplicate HTTP code while keeping Google Gemini and Ollama as dedicated clean adapters.

---

## 3. Unified Interface & Capability Negotiation

```python
@dataclass(frozen=True)
class ProviderCapabilities:
    text_generation: bool = False
    structured_json: bool = False
    embeddings: bool = False
    model_inventory: bool = False
    model_delete: bool = False
    local_execution: bool = True          # False for cloud providers
    requires_api_key: bool = False

@dataclass(frozen=True)
class TokenUsage:
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None

@dataclass(frozen=True)
class ModelInfo:
    name: str
    size_bytes: int | None = None         # None for cloud / unknown size
    context_length: int | None = None
    local: bool = True

@dataclass(frozen=True)
class ProviderHealth:
    provider_id: str
    available: bool
    version: str = ""
    models: tuple[ModelInfo, ...] = ()
    error: str = ""
    latency_ms: float | None = None

@dataclass(frozen=True)
class AIRequest:
    model: str
    system_prompt: str
    user_prompt: str
    temperature: float = 0.0
    max_output_tokens: int = 180
    timeout_seconds: float = 45.0
    response_format: Literal["text", "json"] = "text"

@dataclass(frozen=True)
class AIResponse:
    text: str
    parsed_json: dict[str, object] | None
    latency_seconds: float
    provider_id: str
    model: str
    usage: TokenUsage = TokenUsage()

@dataclass(frozen=True)
class EmbeddingRequest:
    model: str
    texts: tuple[str, ...]
    timeout_seconds: float = 30.0

@dataclass(frozen=True)
class EmbeddingResponse:
    vectors: tuple[tuple[float, ...], ...]
    dimensions: int
    provider_id: str
    model: str
    latency_seconds: float
    usage: TokenUsage = TokenUsage()
```

### `AIProvider` Protocol Methods
- `provider_id: str` (e.g., `"ollama"`, `"openai"`, `"gemini"`, `"nvidia"`, `"lmstudio"`, `"llamacpp"`, `"custom"`)
- `capabilities: ProviderCapabilities`
- `check_health(timeout_seconds: float = 3.0) -> ProviderHealth`
- `list_models(timeout_seconds: float = 3.0) -> tuple[ModelInfo, ...]`
- `generate(request: AIRequest, *, request_guard: Callable[[], bool] | None = None) -> AIResponse`
- `embed(request: EmbeddingRequest) -> EmbeddingResponse` *(raises `CapabilityNotSupportedError` when `capabilities.embeddings` is `False`)*
- `cancel_current_request() -> None` *(thread-safe socket/connection abort matching existing `LocalAIProvider.cancel_current_request`)*

### Normalized Error Hierarchy
`AIProviderError` (base) → `ProviderUnavailableError`, `AuthenticationError` (401/403 — masked, never retried), `RateLimitError` (429 — backoff hint), `ModelNotFoundError`, `InsufficientResourceError`, `InvalidResponseError`, `CapabilityNotSupportedError`, `RequestCancelledError`, `RequestTimeoutError`.

### Capability Negotiation Rules
- **Classification & Summaries** require `structured_json=True` (or `text_generation=True` with strict JSON extraction + schema validation via existing `ActivityClassifier.from_model_response()` and `validate_recommendations()`).
- **Embeddings (future semantic memory)** require `embeddings=True`. A chat provider without embeddings cleanly disables semantic indexing without breaking chat/summaries.
- **Model deletion** (`model_delete=True`) is exposed only for local runtimes that support it (Ollama today).

---

## 4. Provider Evaluation Matrix

| Provider | Implemented Today? | Adapter | Local / Cloud | Auth | JSON Mode | Embeddings | Model List |
|---|---|---|---|---|---|---|---|
| **Ollama** (`127.0.0.1:11434`) | **Yes** (`intelligence/provider.py`) | `OllamaProvider` | Local | None | Yes (`/api/chat` `format=json`) | Yes (`/api/embed`) | Yes (`/api/tags`) |
| **LM Studio** (`127.0.0.1:1234/v1`) | No | `OpenAICompatibleAdapter` | Local | Optional | Yes | Yes (`/v1/embeddings`) | Yes (`/v1/models`) |
| **llama.cpp server** (`127.0.0.1:8080/v1`) | No | `OpenAICompatibleAdapter` | Local | Optional | Yes (`json_object`/schema) | Optional (server flag) | Yes (`/v1/models`) |
| **OpenAI API** | No | `OpenAICompatibleAdapter` | Cloud | Bearer key | Yes | Yes | Yes |
| **NVIDIA NIM** | No | `OpenAICompatibleAdapter` | Cloud *(or self-hosted NIM)* | Bearer key | Yes (model-dependent) | Yes (selected models) | Yes |
| **Google Gemini API** | No | `GeminiProvider` | Cloud | API key header | Yes (`responseMimeType`) | Yes (`embedContent`) | Yes |
| **Generic OpenAI-compatible** | No | `OpenAICompatibleAdapter` | User-specified | Optional Bearer | Configurable | Configurable | Optional |

*Zero extra SDK bloat required:* all adapters can use Python stdlib `http.client` / `urllib` (HTTPS with system CA verification for cloud, fixed loopback for local) — keeping runtime dependencies minimal and easy to audit.

---

## 5. Resource-Aware Operation (Cross-Device Windows PCs)

PAWS AI **never auto-loads or downloads a large local model**, and **never hardcodes hardware guarantees**. Suitability is checked dynamically before every local inference call:

```text
required_ram_bytes = model_size_bytes + estimated_kv_cache(num_ctx) + safety_reserve (1.0 GiB)
is_suitable = available_system_ram_bytes() >= required_ram_bytes
# If GPU VRAM probe succeeds (e.g., nvidia-smi / NVML optional), reduce RAM estimate only when
# model fits in free VRAM; otherwise keep conservative RAM check.
```

| Typical Hardware Profile | Expected Safe Mode | Notes |
|---|---|---|
| **4 GB RAM, no GPU** | **Rule-based + Cloud AI (if opted in)** | Local LLMs are skipped unless a tiny model genuinely clears dynamic free RAM; full analytics & deterministic summaries still work |
| **8 GB RAM** | **Cloud AI or small local model** (e.g., `qwen3:0.6b` ~0.5 GB) | Only if free RAM >= ~1.5 GB at inference time |
| **16 GB RAM, 4 GB GPU** | **Cloud AI or quantized 3B–7B local** | Measured on this host: free RAM fluctuated **`0.78–2.90 GiB`**, so `qwen3:8b` (~5.87 GiB req) is skipped while `qwen3:0.6b` fits when `≥1.5 GiB` free |
| **32 GB+ RAM** | **Broader local model options** (7B–14B+) | Still gated dynamically against competing apps |

### Fallback & Failure Matrix
| Condition | Behavior |
|---|---|
| No provider configured | `InferenceStatus(state="disabled")`; rule classifier + deterministic `AnalyticsEngine` run normally |
| Local model too large for free RAM | `state="insufficient_memory"` with exact GiB reason; fall back to **explicitly configured fallback provider** (cloud only if cloud consent is granted!) else rule classifier |
| Cloud API key missing / 401 | `state="auth_required"`; masked diagnostic, zero retries, fall back to rules or local fallback |
| Provider unreachable / timeout / 429 | `state="unavailable"` / `"rate_limited"`; bounded backoff, fall back safely; valid analytics & observations preserved |
| Invalid JSON / unsupported category | Normalize via `paws_ai/core/taxonomy.py`; if still invalid, `state="failed"`, retain rule result |

---

## 6. Credentials & Privacy Design

### Secure API-Key Storage (`src/paws_ai/core/credentials.py`)
- **`CredentialStore` Protocol:** `get(service, account) -> str | None`, `set(service, account, secret) -> None`, `delete(service, account) -> None`.
- **`WindowsCredentialStore` (primary):** uses Windows Credential Manager (`advapi32.CredWriteW` / `CredReadW` / `CredDeleteW`) via `ctypes` — **zero new dependencies**, OS DPAPI-encrypted per Windows user.
- **`EnvCredentialStore` (override / CI):** read-only fallback reading `PAWS_OPENAI_API_KEY`, `PAWS_GEMINI_API_KEY`, `PAWS_NVIDIA_API_KEY`, `PAWS_CUSTOM_AI_API_KEY` (never written to disk).
- **Hard prohibitions:**
  - Never store plaintext API keys in SQLite (`activity.sqlite3`) or `QSettings` (registry).
  - Never commit `.env` files; keep placeholders only in `.env.example`.
  - Mask keys in UI (`sk-...abcd`) and scrub secrets in all logs and exception messages.

### Privacy & Cloud Consent Controls
- **Hard `local_only_mode: bool = True` default** — when `True`, `AIProviderManager` refuses to instantiate or dispatch to any provider with `capabilities.local_execution == False`, regardless of fallback rules.
- **Explicit Cloud Consent Gate:** enabling a cloud provider requires confirming a one-time consent dialog explaining exactly what is transmitted (`application`, `window_title`, bounded non-suppressed `ocr_text` for classification; aggregate numbers only for daily summaries — **never screenshots, never excluded windows, never `ocr_suppressed_sensitive` rows**).
- **Per-feature routing:** users can independently choose:
  - Primary provider + model (e.g., `ollama / qwen3:0.6b` or `gemini / gemini-2.5-flash`)
  - Optional fallback provider + model (disabled by default; never silently switches from local → cloud without consent)
  - Separate toggle for sending OCR snippets vs metadata-only to cloud.

---

## 7. Current Intelligence Pipeline Compatibility (Ollama Couplings)

| File | Current Ollama Coupling | Migration Path |
|---|---|---|
| `paws_ai/intelligence/provider.py` | Hardcoded `127.0.0.1:11434`, `LocalAIProvider`, `RuntimeStatus`, `LocalModel`, `LoadedModel` | Refactor into `providers/ollama.py` implementing `AIProvider` |
| `paws_ai/intelligence/service.py` | Imports `LocalAIProvider`, `RuntimeStatus`, `LocalModel`; calls `check_runtime()`, `chat_json()` | Depend on `AIProviderManager` + `ProviderHealth` + `resources.py` |
| `paws_ai/intelligence/summary.py` | Calls `provider.chat_json()`, catches `LocalAIError` | Call `provider_manager.generate(AIRequest(..., response_format="json"))`, catch `AIProviderError` |
| `paws_ai/intelligence/settings.py` / `settings_store.py` | `local_ai_enabled`, `model_name` only | Add `primary_provider_id`, `fallback_provider_id`, `local_only_mode`, `cloud_consent_accepted`, `send_ocr_to_cloud` (no keys!) |
| `paws_ai/intelligence/settings_dialog.py` | Hardcoded `"Local Ollama classification"` labels | Provider dropdown, masked key field (via `CredentialStore`), consent banner, env-override indicator |
| `paws_ai/dashboard/components.py` (`ConnectionStatus`) | Hardcoded `"Local AI (Ollama)"` | Display active provider name & `Local` / `Cloud` badge |
| `paws_ai/dashboard/window.py` | `_check_ollama()`, `"Ollama"` strings | Rename to `_check_ai_provider()`, display `ProviderHealth` + `InferenceStatus` |
| `paws_ai/app.py` / `paws_ai/config.py` | `PAWS_LOCAL_AI_*` flags | Keep legacy env vars working as aliases while supporting `PAWS_AI_PROVIDER` / `PAWS_AI_MODEL` / `PAWS_LOCAL_ONLY` |
| `paws_ai/taxonomy.py`, `analytics/engine.py`, `classifier.py` (rules) | **NONE — already 100% provider-independent** | Zero changes needed |

---

## 8. Testing Strategy (When Implemented in Day 2)

1. **Protocol contract tests:** run one shared test suite against every adapter (`OllamaProvider`, `OpenAICompatibleAdapter`, `GeminiProvider`).
2. **Mocked HTTP server tests:** loopback `http.server` simulating 200 JSON, 401 auth failure, 429 rate limit, 500 error, malformed JSON, timeout, and cancellation.
3. **Privacy & Local-Only guard tests:** assert `local_only_mode=True` and missing cloud consent physically block outbound calls; assert `ocr_suppressed_sensitive=True` rows never leave the device.
4. **Resource-gate tests:** simulate 4 GB / 8 GB / 16 GB / 32 GB RAM and verify fallback chain (primary → consented fallback → rules).
5. **Credential-store tests:** verify `WindowsCredentialStore` round-trip (or skipped on non-Windows), log masking, and zero keys written to SQLite/QSettings.
6. **Opt-in live tests:** marked `@pytest.mark.requires_ollama` / `@pytest.mark.requires_cloud_key` so offline CI stays deterministic.
