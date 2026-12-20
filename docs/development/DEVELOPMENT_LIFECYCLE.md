# PAWS AI — Development Lifecycle

This document consolidates the complete engineering history of PAWS AI — from its initial 3D desktop pet foundation through its current modular, local-first productivity companion architecture. It serves as the single authoritative engineering reference, replacing individual handoff, audit, and milestone reports.

> **Repository:** `https://github.com/Kiransindagi/paws_ai`  
> **Primary branch:** `main`  
> **Target platform:** Windows 10/11, Python 3.12+  
> **License status:** Apache License 2.0 (`LICENSE`, `Copyright 2026 Kiran Sindagi`); third-party notices in `THIRD_PARTY_NOTICES.md`

---

## 1. Project Evolution

PAWS AI began as a lightweight Windows desktop companion hosting a transparent, draggable 3D cat pet (`cat.glb`, CC0 1.0) powered by PySide6 and Three.js. It evolved into a local-first AI productivity companion combining:

1. **Interactive 3D Desktop Pet** — frameless translucent always-on-top window with skeletal clip cross-fades, autonomous roaming, cursor reactions, and global shortcuts.
2. **Opt-In Screen Activity Monitoring** — Win32 foreground/idle detection, RAM-only MSS capture, OpenCV change gating, and subprocess-isolated PaddleOCR.
3. **Privacy-First Filtering** — pre-capture process/title exclusions and OCR regex credential suppression.
4. **Productivity Intelligence & Analytics** — authoritative activity taxonomy, rule-first classification, optional LLM refinement, deterministic daily/historical analytics, and partial-retention expiry protection.
5. **Universal AI Provider Architecture** — provider-independent `AIProvider` `Protocol` and privacy-enforcing `AIProviderManager` supporting local and cloud adapters with OS-backed DPAPI credential storage and dynamic RAM/VRAM checks.
6. **Modular Editorial Productivity Dashboard** — six-page PySide6 interface with Light & Dark themes, responsive layouts, daily goals (`QSettings`), and async `QThreadPool` data loading.
7. **Optional Semantic Memory** — opt-in derived-summary storage in SQLite (`memory_embeddings`, schema v3) with hybrid cosine + keyword + recency retrieval, automatic keyword fallback, and transactional deletion cascades.

### Core Engineering Challenges & Decisions

- **GUI responsiveness during CPU OCR:** Solved by isolating PaddleOCR inside a Windows `spawn` subprocess (`PawsOCRWorker`) with downscaled in-RAM PNG IPC and bounded queues, rather than attempting additional Python threads inside the GIL.
- **No fabricated productivity metrics:** Empty days show explicit `"No data yet"` states and dashed missing-data trend placeholders instead of misleading `0%` scores.
- **Local-first by default:** Monitoring, AI inference, cloud access, and semantic memory all default to **off**, enforced inside core managers rather than only UI checkboxes.
- **Right-sized storage:** At 400–1,200 derived memory vectors over 40 days (`< 5.2 MB` total SQLite size), SQLite + NumPy cosine similarity eliminated the dependency and deletion-consistency risks of a separate vector database.
- **Standard Python packaging:** Migrated from a flat root layout to `src/paws_ai/` with centralized, wheel-safe resource resolution (`core/paths.py`).

---

## 2. Initial Architecture and Repository Audit

The initial baseline (`49bf40f`) used a flat `paws_ai/` package (`49` Python modules, ~`13,336` lines) with:

- Flat top-level modules (`app.py`, `config.py`, `tray.py`, `hotkeys.py`, `pet_widget.py`, `behavior.py`, `pet_events.py`, `pet_preferences*.py`, `retention_settings.py`, `settings_dialog.py`).
- Subpackages: `analytics/`, `dashboard/`, `intelligence/`, `monitoring/`, `rendering/`.
- SQLite database at `%LOCALAPPDATA%\PAWS AI\activity.sqlite3` (`user_version = 2`).

### Key Audit Findings

| Area | Initial Verified Finding |
|---|---|
| **OCR & GUI freezing** | PaddleOCR ran in a Python thread holding the CPython GIL: `~2.7 s` warm on `600×200`, `~51.4 s` warm on `1600×900`, causing up to **`22,593 ms`** Qt event-loop stalls (`10` stalls `> 250 ms`). |
| **Dashboard DB access** | `DashboardWindow._on_monitoring_changed()` executed synchronous SQLite reads (`timeline()`, `get_analytics_for_date()`) directly on the GUI thread. |
| **Today's analytics** | Displayed `"No data yet"` because `daily_summaries` excluded today and `AnalyticsEngine` required a persisted summary row. |
| **Historical retention** | Historical productivity collapsed to `0h 00m` after 24 hours because `build_daily_summary()` did not persist derived analytics fields. |
| **Summary AI wiring** | `app.py` did not pass `analytics_engine` into summary generation, and `SummaryPrompt.build()` lacked pre-commit analytics context. |
| **Taxonomy inconsistency** | Mismatched category names (e.g., `administrative` vs `administration`). |
| **Hardcoded AI provider** | `LocalAIProvider` targeted only `http://127.0.0.1:11434`, and `PAWS_LOCAL_AI_ENABLED` / `PAWS_ACTIVITY_INSIGHTS_ENABLED` were not consistently wired. |
| **Monolithic dashboard** | `dashboard/window.py` was **2,822 lines** mixing dual component libraries (`GlassCard`, `StatCard`, etc. vs `PremiumCard`, `MetricCard`, etc.) and holding **63 of 120+** MyPy errors. |
| **Legacy assets** | `assets/monkey/monkey_idle.png` and `monkey.glb` lacked verifiable license provenance (tracked as `BUG-003`). |
| **Packaging & hygiene** | `web/` renderer HTML/JS was missing from wheel `package-data`; `pet_widget.py` and `renderer.py` used fragile `Path(__file__).parents[n]` lookups; `pyproject.toml` used deprecated top-level Ruff keys; `45` repo-wide Ruff warnings existed. |
| **Live DB data quality** | `38` observations: `coding` (`13`), `data_science` (`2`), `unknown` (`23`, `60.5%` — mostly idle/unchanged `WindowsTerminal.exe`, `python.exe`, `explorer.exe`). |

---

## 3. Monitoring and Performance Engineering

### Architecture

- **Foreground & idle detection:** Win32 APIs (`monitoring/capture/windows.py`, `idle.py`).
- **Pre-capture privacy exclusions:** Lock screens, password managers, and sensitive window-title terms skipped before capture (`monitoring/privacy/exclusions.py`).
- **Capture & change gating:** `MSS` captures foreground bounds in RAM only (`screen.py`); `OpenCV` diff skips unchanged frames (`vision.py`). Screenshots are never saved to disk.
- **OCR subprocess isolation (`monitoring/ocr/worker.py`):**
  - Dedicated Windows `spawn` child process (`PawsOCRWorker`) initializing PaddleOCR **once**.
  - In-RAM downscaling to `1280×720` PNG before IPC (`5,760,000 B` BGRA → `93,466 B` PNG, **`61.6×` smaller payload**).
  - Bounded request and result queues (`max_queue_size = 2`) with stale-frame dropping on backpressure.
  - Timeout/crash detection and automatic worker restart (up to `max_restarts = 3`).
  - Parent-death watchdog (`OpenProcess(SYNCHRONIZE)` / `WaitForSingleObject` + `weakref.finalize`) preventing orphan processes.
  - Asynchronous `set_enabled(True)` (`1.87 ms` return) with clean shutdown (`764.6 ms` total).
- **Observability:** `MonitoringHealth` emitted via `status_changed` (state, PID, queue depth, dropped frames, last OCR latency, errors, crashes — zero sensitive content logged).
- **SQLite contention tuning:** `WAL` journal mode, `PRAGMA synchronous = NORMAL`, `PRAGMA busy_timeout = 5000`, `timeout = 5.0`, and read-only `_connect(write=False)` paths.
- **Async dashboard reads:** Moved snapshot, timeline, analytics, and memory reads onto `QThreadPool` via `DashboardWorkerManager` (`500 ms` throttle, burst coalescing, monotonic `request_id` stale-result rejection).

### Verified Before vs. After (PaddleOCR 3.8.0, `1600×900` Frame)

| Mode | Frame | Total OCR Time | Max Main-Thread / Qt Stall | Stalls > 250 ms |
|---|---|---:|---:|---:|
| **Before** (in-process thread) | `1600×900` cold | ~56.6 s | **19,916 ms** | 5 |
| **Before** (in-process thread) | `1600×900` warm | ~51.4 s | **22,593 ms** | 5 (10 total) |
| **After** (`spawn` subprocess) | `1600×900 → 1280×720` PNG cold | 54.47 s | **34.2 ms** | **0** |
| **After** (`spawn` subprocess) | `1600×900 → 1280×720` PNG warm | 42.69 s | **34.2 ms** | **0** |

Live Win32 capture probe verified `Antigravity IDE.exe` (`1920×1080`, `idle_s=112.5`, `changed=True`), and live OCR benchmark verified `22/22` lines recognized at confidence `0.995`.

---

## 4. Productivity Intelligence and Analytics

- **Authoritative taxonomy (`src/paws_ai/core/taxonomy.py`):** Single source of truth shared across classification prompts, rules, database reads, analytics, summaries, dashboard labels, and tests, with backward-compatible legacy alias normalization (e.g., `administration` → `administrative`).
- **Rule-first classification (`intelligence/classification/`, `intelligence/service.py`):** Deterministic rules execute first; optional LLM refinement is gated by monitoring state, RAM headroom, rate limits, and `ocr_suppressed_sensitive`. `InferenceStatus` reports clear skip/failure reasons instead of silent `unknown` downgrades.
- **Deterministic analytics (`intelligence/analytics/engine.py`):**
  - Calculates today's live metrics directly from observations (`source="live"`) with no summary row required.
  - Returns `None` when empty (distinguishing missing data from zero activity).
  - Extracts work sessions (`>= 3` consecutive productive observations), context switches, idle periods, distraction score, productivity trend, and peak productive hour.
- **Persisted daily summaries (`intelligence/summaries/builder.py`):** `build_daily_summary()` persists `productive_seconds`, `unproductive_seconds`, `neutral_seconds`, `work_sessions`, `context_switch_count`, `context_switches`, `idle_periods`, `productivity_trend`, `distraction_score`, `peak_productive_hour`, and `most_productive_category` in `payload_json`.
- **Partial-retention expiry fix:** Because 24 h retention deletes `activity_observations` row-by-row, a committed summary can briefly coexist with only late-day rows. `_resolve_day_analytics()` prefers the complete committed summary whenever remaining observation duration is lower than the summary total (verified on live DB day `2026-12-17`: restored full `494.8 s` active / `247.3 s` productive vs `73.3 s` partial rows).
- **Pre-commit AI summary context:** `SummaryPrompt.build()` receives pre-computed `analytics` directly (independent of summary persistence). Optional local/AI recommendations never overwrite deterministic metrics; failures propagate for `RetentionManager` retry or fall back cleanly when requested.
- **Separation of fact vs interpretation:** Dashboard and prompts distinguish `Measured`, `Deterministic`, `Memory`, and `AI` origins.

### Real Live Database Data Quality Audit (`%LOCALAPPDATA%\PAWS AI\activity.sqlite3`)

- **38 observations** (`9` idle, `26` `screen_changed`, `0` OCR suppressed, `12` null OCR).
- **Categories:** `unknown` `23` (`60.5%`, `1,483.8 s`, avg conf `0.39`), `coding` `13` (`1,144.1 s`, avg conf `0.87`), `data_science` `2` (`30.0 s`, avg conf `0.90`).
- **Why rows remained `unknown`:** `WindowsTerminal.exe` (`14`: `9` idle, `3` unchanged, `2` w/ OCR), `python.exe` (`5`: rule table lacks generic script patterns), `explorer.exe` (`3`: neutral file browsing), `ChatGPT Classic.exe` (`1`).
- **Other metrics:** `10` consecutive duplicate `(application, window_title)` rows, `11` active app switches, `3` `0.0 s` initial-poll rows, avg non-null OCR confidence `0.908`.

---

## 5. Professional Python Architecture Migration

- **Checkpoint commit:** `2dd5dd7` preserved the stabilized pre-migration baseline safely.
- **Package migration (`ac8cd56`):** Migrated all `49` original `.py` modules via `git mv` into `src/paws_ai/` (`app/`, `core/`, `monitoring/{capture,ocr,privacy}/`, `storage/`, `intelligence/{analytics,classification,providers,summaries}/`, `dashboard/`, `pet/rendering/`). Applied `170` import/patch updates across `46` files; verified `59/59` imports OK and **`0` top-level import cycles**.
- **Layer boundary separation:** Extracted `build_daily_summary()` verbatim from `storage/database.py` into `intelligence/summaries/builder.py`, leaving `storage/database.py` with **0 upward imports**.
- **Centralized paths (`src/paws_ai/core/paths.py`):** Replaced fragile `Path(__file__).parents[n]` lookups with wheel-safe resolution for `data_dir()`, `default_activity_database_path()`, `assets_dir()`, `pet_model_path()`, `branding_logo_path()`, and `importlib.resources`-based `renderer_web_dir()` / `renderer_html_path()` / `renderer_bundle_path()`.
- **Packaging (`pyproject.toml`):**
  - `setuptools` `src/` discovery (`where = ["src"]`, `include = ["paws_ai*"]`).
  - GUI entry point: `paws-ai = "paws_ai.app.bootstrap:main"`.
  - `[tool.setuptools.package-data]` bundles `web/*.html` and `web/*.js`.
  - `[tool.setuptools.data-files]` bundles `assets/pet/cat.glb`, `assets/pet/LICENSE.txt`, and `assets/branding/paws-ai-logo.png`.
  - Base dependencies include `PySide6`, `pynput`, and `numpy>=1.26,<2`; `[monitoring]` holds `mss`, `opencv-contrib-python`, `paddlepaddle`, `paddleocr`, and `pywin32`.
  - Removed unapproved MIT license metadata and updated URLs to `https://github.com/Kiransindagi/paws_ai`.
  - Migrated Ruff config to `[tool.ruff.lint]`, set pytest `pythonpath = ["src"]`, and set mypy `mypy_path = "src"`.
- **Wheel validation:** Final wheel `paws_ai-0.1.0-py3-none-any.whl` (`1,341,345` bytes, `107` entries) verified to contain `web/`, `cat.glb`, `LICENSE.txt`, and `branding/paws-ai-logo.png` while excluding `pet_candidates`, `node_modules`, `monkey_idle`, and `activity.sqlite3`.
- **Runtime compatibility:** Verified `QWebEngineView` loopback rendering, Windows `spawn` OCR worker imports, and read-only compatibility with the existing user SQLite database.

---

## 6. Universal AI Provider Architecture

### Core Contracts (`src/paws_ai/intelligence/providers/`)

- **`base.py`:** `AIProvider` `typing.Protocol`, `ProviderCapabilities`, `TokenUsage`, `ModelInfo`, `ProviderHealth`, `AIRequest`, `AIResponse`, `EmbeddingRequest`, `EmbeddingResponse`, `is_ai_provider()` (inspects `type(obj)` so `MagicMock` never falsely matches), and normalized error hierarchy (`AIProviderError`, `AuthenticationError`, `CapabilityNotSupportedError`, `InsufficientResourceError`, `InvalidResponseError`, `ModelNotFoundError`, `PrivacyPolicyError`, `ProviderUnavailableError`, `RateLimitError`, `RequestCancelledError`, `RequestTimeoutError`).
- **`resources.py`:** Dynamic RAM (`GlobalMemoryStatusEx`) + optional NVIDIA VRAM (`nvidia-smi`, `1.5 s` timeout) assessment with KV-cache estimate and `1.0 GiB` OS safety reserve (`256 MiB` VRAM reserve). Safely rejects missing or unknown-size local models without crashing or auto-downloading. Supports 4 GB RAM machines via rules-only or consented cloud mode.
- **`credentials.py` (`src/paws_ai/core/credentials.py`):** `CredentialStore` `Protocol`, `WindowsCredentialStore` (Win32 `advapi32` DPAPI generic credentials, zero plaintext fallback, safe non-Windows import), `EnvCredentialStore` (`PAWS_<PROVIDER>_API_KEY`), `ChainedCredentialStore`, and `mask_credential()`.
- **`manager.py`:** `ProviderPolicy` and `AIProviderManager` enforcing:
  - `local_only_mode = True` default (blocks all cloud calls before any network I/O).
  - `cloud_consent_granted = False` default.
  - `allow_local_to_cloud_fallback = False` default (no silent local→cloud fallback).
  - Capability checks, dynamic resource checks, credential presence, timeout/cancellation, and explicit fallback routing.
- **`registry.py`:** `ProviderConfig`, `BUILTIN_PROVIDER_CONFIGS`, `build_provider_manager()`, `register_builtin_providers()`, and `test_provider_connection()`.

### Implemented Adapters (Zero New Third-Party SDKs — stdlib `http.client`)

| Provider ID | Module | Default Base URL | Mode | Auth | Text | JSON | Embed | Model List | Delete |
|---|---|---|---|---|---|---|---|---|---|
| `ollama` | `ollama.py` | `http://127.0.0.1:11434` | Local | None | Yes | Yes | Yes (`/api/embed`) | Yes | Yes |
| `lmstudio` | `openai_compat.py` | `http://127.0.0.1:1234/v1` | Local | Optional | Yes | Yes (`json_object` + fallback) | Yes | Yes | No |
| `llamacpp` | `openai_compat.py` | `http://127.0.0.1:8080/v1` | Local | Optional | Yes | Yes (`json_object` + fallback) | No* | Yes | No |
| `custom` | `openai_compat.py` | `http://127.0.0.1:8000/v1` | Configurable (Local default) | Optional | Yes | Yes (`json_object` + fallback) | No* | Yes | No |
| `openai` | `openai_compat.py` | `https://api.openai.com/v1` | Cloud | Bearer key | Yes | Yes | Yes | Yes | No |
| `nvidia` | `openai_compat.py` | `https://integrate.api.nvidia.com/v1` | Cloud | Bearer key | Yes | Yes (`json_object` + fallback) | Yes | Yes | No |
| `gemini` | `gemini.py` | `https://generativelanguage.googleapis.com/v1beta` | Cloud | `x-goog-api-key` | Yes | Yes (`responseMimeType`) | Yes | Yes | No |

*\*Server-flag / endpoint dependent. OpenAI-compatible adapters automatically retry once without `response_format` when an endpoint returns HTTP `400`/`422` and strip optional markdown fences before strict JSON validation. Local servers that omit model byte sizes on `/v1/models` are conservatively rejected by `resources.py` rather than blindly loaded.*

---

## 7. Dashboard Engineering

- **Monolith decomposition (`2ad0fb6`):** Replaced the 2,819-line `dashboard/window.py` and duplicate `components.py` with:
  - `themes/{tokens,light,dark}.py` — single authoritative palette, spacing, radius, typography, and QSS generator.
  - `components/{cards,metrics,charts,calendar_goals,navigation}.py` — `SurfaceCard`, `DarkFocusCard`, `CollapsibleCard`, `StatusPill`, `BasisTag`, `MetricTile`, `HeroOverviewCard`, `PillBarTrendChart`, `CategoryBarChart` (`compact` + standard), `DailyUsageChart`, `Sparkline`, `MiniMonthCalendarCard`, `DailyGoalsCard`, `TopHeaderBar`, `FloatingNavRail`.
  - `pages/{overview,activity,insights,memory,pet_studio,privacy}.py` — six focused views.
  - `goals.py` — `DailyGoalStore` persisted in `QSettings` (zero SQLite schema change).
  - `data.py` & `workers.py` — privacy-safe view models computed strictly off the GUI thread.
  - `window.py` — lean coordinator preserving compatibility widget references.
- **Stabilization & type safety (`18f1383`):**
  - Cleared **all dashboard MyPy errors: `63+` (monolith) → `24` (post-redesign) → `0` errors across `23` files** using narrowed types and lightweight `Protocol`s (`_SignalLike`, `_MonitoringLike`, `_IntelligenceLike`, `_PetLike`), with zero blanket `Any` and zero `type: ignore`.
  - Added responsive `< 960 px` viewport breakpoint in `OverviewPage` (`1440×900` & `1280×800` 3-column bento; `1024×680` 2-column + bottom Calendar/Daily Plan row).
  - Prevented header pill clipping (`"Unavailable"` never truncates), added compact chart bar labels (`slot < 44 px`), ensured unclipped `Mo`–`Su` calendar columns, balanced `ActivityPage` tables (`App` header), and replaced missing-glyph boxes with universal `●`/`○` and `+`/`−`.
  - Added 5 stabilization tests verifying goal restart persistence & clamping, AI status accuracy, zero GUI-thread DB reads across repeated monitoring toggles & navigation, 3D pet drag/visibility coexistence, and responsive resize behavior.
- **Official branding integration:**
  - Owner-supplied `1024×1024` RGB logo saved losslessly to `assets/branding/paws-ai-logo.png` (`340,405` bytes).
  - Wired via `branding_logo_path()` into `FloatingNavRail` (`38×38` rounded `#000000` badge), `PrivacyPage` (**About PAWS AI** card), `DashboardWindow.setWindowIcon()`, `README.md`, and wheel `data-files`.
  - Visually inspected 6 clean sample-data screenshots under `docs/screenshots/`.

---

## 8. Semantic Memory

Implemented under `src/paws_ai/intelligence/memory/` (`9` strictly-typed modules, **`0` MyPy errors**, **`0` Ruff errors**):

- `models.py` — `MemoryType` (`daily_summary`, `work_session`, `focus_pattern`, `distraction_pattern`, `goal_context`, `recommendation_outcome`), `MemoryRecord`, `RetrievedMemory`, `MemoryStatus`, `IngestReport`, `DimensionMismatchError`.
- `deduplication.py` — normalization (600-char cap), SHA-256 `content_hash`, stopword-filtered keywords, batch dedup, and `is_sensitive_text()` (reusing OCR regexes, default exclusions, email/SSN/card-like checks).
- `summarization.py` — pure derived abstract generation from `DailySummary`, `DailyAnalytics`, filtered recommendations, and user-approved goals (never screenshots, raw OCR, or window titles).
- `embeddings.py` — provider-agnostic `EmbeddingClient` over `AIProviderManager` (privacy gates, installed-model check, RAM check, zero auto-download) + compact little-endian `float32` BLOB packing/unpacking (`numpy 1.26.4`).
- `repository.py` — transactional SQLite CRUD over `memory_embeddings` with atomic `save_batch()` rollback and dimension compatibility checks.
- `retrieval.py` — hybrid retrieval (`55%` cosine + `20%` keyword Jaccard + `15%` exponential recency decay + `10%` type weight) with relevance gating, near-duplicate suppression, and automatic `keyword_fallback` mode.
- `retention.py` — expired cleanup and `purge_orphaned_summary_memories()`.
- `service.py` — `SemanticMemoryService` enforcing opt-in gating (`PAWS_SEMANTIC_MEMORY_ENABLED=0`), non-blocking daemon worker (`queue.Queue(maxsize=16)`), clean shutdown, status diagnostics, and prompt-context formatting.

### Schema v2 → v3 Migration & Cascades

- Added `memory_embeddings` table and 4 indexes (`idx_memory_date`, `idx_memory_type_date`, `idx_memory_expires`, `idx_memory_provider_dim`), bumping `PRAGMA user_version = 3`.
- Transactional cascade deletion added in `delete_day()` (preserving legacy return keys `{"observations", "summaries", "jobs"}`), `delete_all_data()` (adding `"memories"`), `delete_expired_summaries()`, and `RetentionManager.run()` (`MaintenanceReport.memories_deleted = 0`).
- Verified across 5 disposable-DB tests (`tests/integration/test_db_migration_v2_to_v3.py`): row preservation, 4 indexes, repeated-init idempotency, interrupted partial-migration recovery, backup/restore parity, and batch transaction rollback.

### Measured Benchmarks (`numpy 1.26.4`, Temp SQLite, 10-Query Average)

| Count | Dim | Reference Model | Batch Insert | Avg Retrieve | Payload Size | Total SQLite File |
|---:|---:|---|---:|---:|---:|---:|
| 400 | 384 | `all-minilm` | 107.8 ms | **63.95 ms** | 668.4 KB | **964.0 KB** |
| 400 | 768 | `nomic-embed-text` | 177.6 ms | **100.92 ms** | 1,268.4 KB | **1,764.0 KB** |
| 1,200 | 384 | `all-minilm` | 301.4 ms | **185.30 ms** | 2,006.0 KB | **2,752.0 KB** |
| 1,200 | 768 | `nomic-embed-text` | 508.8 ms | **296.32 ms** | 3,806.0 KB | **5,156.0 KB** |

Constrained 4 GB RAM scenario (no embedding model installed): cleanly stored derived summaries with `keyword_fallback`, clear diagnostic reason, zero model downloads, and zero crashes.

---

## 9. Security and Privacy Engineering

- **Safe defaults:** Monitoring off, AI inference off, `local_only_mode = True`, `cloud_consent_granted = False`, `allow_local_to_cloud_fallback = False`, semantic memory off.
- **RAM-only screenshots:** MSS captures stay in memory; never written to disk.
- **Best-effort filtering:** Excludes lock screens, password managers, sensitive window titles, and OCR credential/token regexes (`JWT`, AWS/GitHub/API keys).
- **OS-backed credentials:** Windows Credential Manager (DPAPI) via `CredentialStore`; never stored in SQLite or `QSettings`, never shown in UI or logs.
- **Semantic memory exclusions:** Blocks credentials, OTPs, emails, SSNs, card-like numbers, excluded processes, and sensitive title terms before storage or embedding.
- **Retention & deletion:** 24 h detail observations (deleted only after summary commit), 40 d daily summaries & memories, confirmed single-day / single-memory / clear-all / delete-all flows with transactional cascades.
- **Honest limitations:** MSS captures foreground bounding rectangles (overlapping windows may appear); filters are best-effort; temporary 24 h SQLite observations are unencrypted at rest (BitLocker recommended).

---

## 10. Testing and Quality Engineering

Skipped tests are reported **separately** and never counted as passed. Overlapping targeted suites are not summed into offline totals.

| Checkpoint | Commit | Offline Python (Pass / Skip / Fail) | Live Ollama | Live OCR | JS Tests | Ruff / MyPy / Packaging Notes |
|---|---|---|---:|---:|---:|---|
| Stabilization & Audit | `2dd5dd7` | 260 / 2 / 0 | 9 / 0 | 1 / 0 (`34.2 ms` max stall) | 5 / 0 | Ruff repo: 45; MyPy repo: 120+; startup `rc=0` |
| `src/` Migration & Packaging | `ac8cd56` | 264 / 2 / 0 | 9 / 0 | 1 / 0 (`34.8 ms` max stall) | 5 / 0 | Wheel `923 KB` / 72 entries; 0 import cycles; startup `rc=0` |
| AI Provider Core | `01ef0d3` | 287 / 2 / 0 | 9 / 0 | — | 5 / 0 | Scoped Ruff: 0; startup `rc=0` |
| Provider Adapters | `fb71451` | 295 / 2 / 2* (fixed → 33/33 adapters) | 9 / 0 | — (54/54 worker/mon) | 5 / 0 | Scoped Ruff: 0; external `monkey_idle.png` failure noted |
| Modular Dashboard | `2ad0fb6` | 300 / 2 / 1† | — | — | 5 / 0 | Scoped Ruff: 0; Dashboard MyPy: 24 errors (down from 63+) |
| Dashboard Stabilization | `18f1383` | 307 / 2 / 0 | 9 / 0 | — (54/54 worker/mon) | 5 / 0 | Scoped Ruff: 0; Dashboard MyPy: **0 / 23 files**; startup `rc=0` |
| Semantic Memory | `e8666f7` | 325 / 2 / 0 | 9 / 0 | — | 5 / 0 | Scoped Ruff: 0; Memory + Dashboard MyPy: **0 / 32 files**; startup `rc=0` |
| **Release Preparation (Final)** | *(HEAD)* | **330 / 2 / 0** (+17 subtests) | **9 / 0** | — (11/11 `test_ocr_worker`) | **5 / 0** | Scoped Ruff: 0; Scoped MyPy: **0 / 33 files**; Repo Ruff: 55; Repo MyPy: 37 / 91 files; Wheel `1.34 MB` / 107 entries; startup `rc=0`; 0 broken links / 0 public milestone leaks |

*\*Initial test-fixture issues resolved immediately (`33/33` passed); remaining `1` was external `monkey_idle.png`.*  
*†Sole failure was externally deleted `assets/monkey/monkey_idle.png`, permanently resolved in `18f1383`.*

The 2 skipped tests in offline runs are `LiveOllamaSummaryTests` (run live separately: `9/9`) and `LiveSubprocessPaddleOCRTests` (verified live: `1/1`).

---

## 11. Bugs and Engineering Resolutions

### Resolved

| Issue | Resolution |
|---|---|
| OCR GIL starvation freezing Qt GUI (`22,593 ms` stalls) | Isolated PaddleOCR in Windows `spawn` subprocess (`max_qt_gap_ms = 34.2 ms`, `0` stalls `> 250 ms`). |
| Synchronous dashboard DB reads on GUI thread | Moved reads to `QThreadPool` via `DashboardWorkerManager` with throttling & stale-result rejection. |
| Today's analytics showing `"No data yet"` | Computed live analytics directly from observations (`source="live"`) without requiring a summary row. |
| Historical productivity resetting to `0h 00m` | Persisted full derived analytics inside `daily_summaries.payload_json`. |
| Partial-retention expiry shadowing completed days | Added `_resolve_day_analytics()` preferring complete committed summaries (`2026-12-17` restored to `494.8 s`). |
| Category taxonomy mismatch (`administrative` / `administration`) | Consolidated authoritative taxonomy in `core/taxonomy.py` with legacy read compatibility. |
| Maintenance loop spinning on failing summary (`BUG-001`) | Joined `summary_jobs` in `next_maintenance_deadline()` (`status='completed'` only); verified via `test_activity_store.py`. |
| Low-RAM inference silently failing / env vars unwired | Added `resources.py`, `InferenceStatus`, and env-var precedence in `resolve_local_ai_settings()`. |
| Dashboard compact overflow & missing-glyph boxes | Added `< 960 px` reflow, header pill minimum sizes, compact chart labels, balanced Activity tables (`App`), and universal `●`/`○` + `+`/`−` glyphs. |
| `Personality(str, Enum)` Qt combo coercion bug | Coerced `QComboBox.currentData()` cleanly in `PetStudioPage.current_preferences()`. |
| Dashboard type-safety debt (`63+` MyPy errors) | Resolved to **`0` errors across `23` dashboard files** with genuine annotations and `Protocol`s. |
| Obsolete unverified `monkey_idle.png` test (`BUG-003`) | Removed unverified asset; replaced obsolete test with CC0 `assets/pet/cat.glb` + 3D `PetWidget` tests (`20/20`). |
| Wheel missing renderer/branding assets | Fixed `pyproject.toml` `package-data` / `data-files` and `core/paths.py`. |
| Schema v2 → v3 migration safety | Verified preservation, indexes, idempotency, partial recovery, backup/restore, and rollback on disposable DBs. |

### Outstanding Limitations

- Warm CPU OCR latency (`~42.7 s` on `1280×720` CPU frames; non-blocking in subprocess).
- Elevated `unknown` share on generic terminal/script windows in historical live DB (`23/38`).
- Overly aggressive full-frame OCR suppression on single keyword matches (`TD-011`).
- Zero-duration first poll after start/resume (`3/38` rows) and consecutive duplicate rows (`10/38`).
- Broad substring title matching in `exclusions.py` (`BUG-002`).
- Unencrypted temporary 24 h SQLite OCR observations on disk.
- Startup empty DB creation before monitoring opt-in (`Q-001`).

---

## 12. Final Architecture

```text
PAWS AI (src/paws_ai/)
   |
   +-- Desktop Application (app/)
   |     +-- bootstrap.py (Composition Root & Qt Lifecycle)
   |     +-- tray.py (System Tray Controls)
   |     +-- hotkeys.py (Global Shortcuts)
   |
   +-- Monitoring (monitoring/)
   |     +-- capture/ (Win32 Foreground, Idle, MSS RAM-Only Capture, OpenCV Diff)
   |     +-- privacy/ (Pre-Capture Process & Title Exclusions)
   |     +-- ocr/ (spawn Subprocess Worker, Bounded Queues, Sensitive Regex Filter)
   |
   +-- Intelligence (intelligence/)
   |     +-- classification/ (Rule-First Classifier + Activity Analyzer)
   |     +-- analytics/ (Deterministic Daily & Rolling Analytics Engine)
   |     +-- providers/ (AIProvider Protocol, Manager, Resources, Ollama, OpenAI-Compat, Gemini)
   |     +-- summaries/ (Daily Summary Builder + Optional Context-Aware AI Prompts)
   |     +-- memory/ (Opt-In Derived Memory, Embeddings, Hybrid Retrieval, Retention)
   |
   +-- Storage (storage/)
   |     +-- SQLite WAL (Schema v3: observations, summaries, jobs, memory_embeddings)
   |     +-- RetentionManager & Transactional Deletion Cascades
   |
   +-- Dashboard (dashboard/)
   |     +-- themes/ (Light & Dark Design Tokens + QSS)
   |     +-- components/ (Cards, Metrics, Charts, Calendar, Goals, Nav Rail)
   |     +-- pages/ (Overview, Activity, AI Insights, Memory, Pet Studio, Privacy + About)
   |     +-- workers.py (Async QThreadPool Snapshot Worker)
   |
   +-- Desktop Pet (pet/)
         +-- Transparent Draggable PetWidget + BehaviorController
         +-- Loopback Three.js QWebEngine Renderer (assets/pet/cat.glb, CC0 1.0)
```

---

## 13. Final Repository Structure

```text
PAWS AI/
├── .github/
│   ├── ISSUE_TEMPLATE/ (bug_report.md, feature_request.md)
│   ├── PULL_REQUEST_TEMPLATE.md
│   └── workflows/ci.yml
├── assets/
│   ├── branding/paws-ai-logo.png
│   ├── pet/ (cat.glb, LICENSE.txt)
│   └── pet_candidates/ (evaluation & recovery backup; excluded from wheels)
├── docs/
│   ├── README.md
│   ├── ASSET_LICENSES.md
│   ├── BUG_TRACKER.md
│   ├── TEST_REPORT.md
│   ├── getting-started/ (installation.md, first-run.md, troubleshooting.md)
│   ├── user-guide/ (dashboard.md, monitoring.md, ai-providers.md, semantic-memory.md, privacy.md)
│   ├── architecture/overview.md
│   ├── development/ (setup.md, DEVELOPMENT_LIFECYCLE.md)
│   ├── release/release-checklist.md
│   ├── screenshots/ (6 sample-data PNG screenshots)
│   └── archive/ (pre-audit-2026-12-20/ & early audit records)
├── src/paws_ai/ (app, core, monitoring, storage, intelligence, dashboard, pet)
├── tests/ (unit, integration, e2e)
├── .env.example
├── .gitignore
├── CHANGELOG.md
├── CODE_OF_CONDUCT.md
├── CONTRIBUTING.md
├── LICENSE
├── pyproject.toml
├── README.md
├── requirements.txt
├── requirements-monitoring.txt
├── SECURITY.md
└── THIRD_PARTY_NOTICES.md
```

---

## 14. Release Readiness and Remaining Work

- **Completed & verified:** Modular `src/` layout, Apache License 2.0 (`LICENSE` + `THIRD_PARTY_NOTICES.md` + PEP 639 `Apache-2.0` wheel metadata), wheel packaging & resource resolution, official branding, clean public docs (`0` broken links, `0` milestone leaks), GitHub templates, DB v2 → v3 migration suite, `330 passed / 2 skipped / 0 failed` offline suite, live Ollama `9/9`, OCR worker `11/11`, JS `5/5`, startup/shutdown `rc=0`.
- **Blocked (owner action required before publishing):**
  1. Decide whether unverified candidate archives under `assets/pet_candidates/` (`gobkit-vol6/Proboscismonkey.glb` and `2` `.zip` archives, already excluded from wheels) should stay in the public Git repository.
  2. Reconcile the local repository with the existing GitHub repository (`https://github.com/Kiransindagi/paws_ai`) and push / create a release tag manually after owner review.
- **Pending non-blocking improvements:**
  - Clean up remaining repo-wide Ruff (`55` items) and MyPy (`37` items across `17` of `91` files).
  - Run GitHub Actions CI + `pip-audit` after pushing.
  - Tune CPU OCR latency, expand rule classification tables, decide `Q-001`, evaluate SQLite encryption at rest, and build a Windows installer bundle.
