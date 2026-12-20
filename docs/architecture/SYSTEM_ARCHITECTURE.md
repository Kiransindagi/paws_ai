# PAWS AI — System Architecture (as built)

Last verified: 2026-12-20 (Day 2 / Part 2 `src/paws_ai/` migration complete; see [DAY2_PART2_MIGRATION_REPORT.md](DAY2_PART2_MIGRATION_REPORT.md)).
Note: the package now lives under `src/paws_ai/` (`app/`, `core/`, `monitoring/{capture,ocr,privacy}/`, `storage/`, `intelligence/{analytics,classification,providers,summaries}/`, `dashboard/`, `pet/rendering/`), with centralized path resolution in `src/paws_ai/core/paths.py` and `build_daily_summary()` moved into `src/paws_ai/intelligence/summaries/builder.py`.
This document describes the code as it exists. It is not a design target.
Earlier versions are kept in `docs/archive/pre-audit-2026-12-20/`. Those versions described modules that do not
exist (`paws_ai/pet/`, `paws_ai/platform/`, `paws_ai/utils/logging.py`).

## 1. Runtime topology

One Python 3.12 process (`python -m paws_ai` → `paws_ai/__main__.py` → `paws_ai.app.main`) plus one isolated OCR child process (`PawsOCRWorker`) handle the runtime:

| Process / Thread | Owner | Work |
|---|---|---|
| Qt GUI (main) | `QApplication` | Pet widget, tray, dashboard, dialogs, and all signal delivery |
| `PawsActivityMonitor` (daemon `threading.Thread`) | `ActivityMonitoringController` | SQLite init, retention, Win32 window/idle detection, MSS capture, OpenCV change detection, IPC to OCR worker, persistence |
| `PawsOCRWorker` (spawned child process) | `SubprocessOCRRecognizer` (`monitoring/ocr_worker.py`) | Dedicated PaddleOCR 3.8.0 engine (initialized once), `1280×720` in-RAM PNG decoding, stale-frame draining, auto-exit if parent dies |
| Intelligence worker (daemon `threading.Thread`) | `ActivityIntelligenceController` | Rule-based classification, optional Ollama HTTP calls, insights, pet events |
| `QThreadPool` workers | `DashboardWorkerManager` | Throttled, coalesced dashboard snapshot + timeline + analytics queries (SQLite) |
| Renderer HTTP server thread | `PetModelView` (`rendering/renderer.py`) | Serves the Three.js bundle and `cat.glb` to QtWebEngine on loopback |
| pynput listener | `GlobalHotkeys` | Ctrl+Alt+P / Ctrl+Alt+Q |
| QtWebEngine (Chromium) child processes | Qt | WebGL rendering of the 3D pet |

As of Day 1 / Part 2 (2026-12-20), PaddleOCR runs in an isolated `spawn` subprocess with bounded IPC queues (`max_queue_size=2`), eliminating GIL starvation of the Qt event loop.

## 2. Module map

```
paws_ai/
  app.py                 composition root: builds every object, resolves env/QSettings, wires signals
  taxonomy.py            authoritative ActivityCategory enum, aliases, normalization, productivity buckets, labels
  config.py              Settings.from_environment() reads PAWS_* environment variables
  tray.py                QSystemTrayIcon menu (show pet, dashboard, monitoring toggle, settings, exit)
  hotkeys.py             pynput global hotkeys
  pet_widget.py          frameless transparent pet window; hosts PetModelView
  behavior.py            pet behaviour state machine (movement, sleep, reactions)
  pet_events.py          PetEvent enum (events sent from intelligence to the pet)
  pet_preferences*.py    pet preferences dataclass + QSettings store
  retention_settings.py  retention overrides in QSettings
  settings_dialog.py     pet settings dialog
  rendering/             QWebEngineView + local HTTP server + Three.js (web/scene.js → scene.bundle.js via esbuild)
  monitoring/
    service.py           ActivityMonitoringController (worker thread, Qt signals)
    pipeline.py          ActivityPipeline.poll(): idle → foreground → exclusion → capture → change → OCR → observation
    windows.py           Win32 foreground window, title, process, bounds (pywin32)
    idle.py              GetLastInputInfo idle seconds
    capture.py           MSS capture of the foreground-window rectangle, held in RAM only
    vision.py            OpenCV downscaled grayscale diff (screen-change gate)
    ocr_worker.py        SubprocessOCRRecognizer: spawn worker, 1280×720 PNG IPC, bounded queues, recovery, watchdog
    ocr.py               OCRProcessor (cancellable + legacy) + PaddleOCRRecognizer + sensitive-text suppression
    exclusions.py        process and title-substring exclusion policy (runs before capture)
    scheduler.py         adaptive interval (5 s base, backoff to 60 s, 60 s when idle)
    database.py          ActivityStore (SQLite WAL, schema v2), build_daily_summary
    retention.py         RetentionManager: enqueue completed days, summarise, purge
    diagnostics.py       structured "monitor stage=..." log lines
  intelligence/
    service.py           ActivityIntelligenceController (queue, cache, rules first, then optional LLM)
    classifier.py        rule tables + model prompt/response validation
    provider.py          LocalAIProvider: http.client → 127.0.0.1:11434 (Ollama) only
    analyzer.py          ProductivityAnalyzer: focus/distraction insights → PetEvents
    summary.py           daily summary generator (local aggregate + optional Ollama recommendations)
    settings*.py         LocalAISettings (default model qwen3:8b, AI disabled) + QSettings store + dialog
    models.py            ActivityCategory, ActivityClassification, ProductivitySignal
  analytics/engine.py    AnalyticsEngine: daily analytics, rolling history, trends, distraction score
  dashboard/
    window.py            DashboardWindow (~2,600 lines, 6 pages: Overview, Activity, AI, Memory, Pet, Privacy)
    components.py        glass cards, status pills, insight panels
    charts.py            QPainter charts
    data.py              DashboardData / DashboardSnapshot (read-only SQLite access)
    workers.py           QRunnable workers + DashboardWorkerManager
```

## 3. Signal wiring (from `app.py`)

```mermaid
flowchart LR
  Tray["PetTray: Enable local monitoring"] -->|set_enabled| MON[ActivityMonitoringController]
  Dash["DashboardWindow: Privacy switch"] -->|set_enabled| MON
  MON -->|monitoring_changed| INT[ActivityIntelligenceController]
  MON -->|monitoring_changed| Tray
  MON -->|monitoring_changed| Dash
  MON -->|observation_saved id,obs| INT
  MON -->|error_occurred| Tray
  INT -->|pet_event_requested| PET[PetWidget]
  INT -->|runtime_status_changed| Dash
  INT -->|error_occurred| Tray
  INT -->|update_classification| DB[(SQLite activity.sqlite3)]
  MON -->|add_observation| DB
  Dash -->|QThreadPool snapshot| DB
```

`set_enabled()` itself is non-blocking. It sets a `threading.Event`, wakes the worker, and emits `monitoring_changed`.
The heavy work runs later, on the worker thread.

## 4. Monitoring data flow (actual)

```mermaid
flowchart TD
  A["Idle check (GetLastInputInfo)"] --> B["Foreground window (win32gui)"]
  B --> C{"Exclusion policy: lock screen, process list, title substrings"}
  C -- excluded --> X["No observation (interval reset)"]
  C -- idle --> I["Idle observation (no capture, no OCR)"]
  C -- ok --> D["MSS grab of window rect (RAM)"]
  D --> E{"OpenCV change ratio >= 1.5%"}
  E -- unchanged --> F["Observation without OCR"]
  E -- changed --> G["PaddleOCR predict (same process, worker thread)"]
  G --> H{"Sensitive regex on OCR text"}
  H -- match --> H1["OCR text dropped, flag set"]
  H -- clean --> H2["OCR text kept"]
  H1 --> P
  H2 --> P
  F --> P
  I --> P
  P["ActivityStore.add_observation (category='unclassified')"] --> Q["observation_saved signal"]
  Q --> R["Intelligence queue"]
  R --> S{"Rules: confident?"}
  S -- yes --> U["update_classification"]
  S -- "no, AI enabled, model installed, memory ok, rate limit ok" --> T["Ollama /api/chat JSON"]
  T --> U
  U --> V["Analyzer → insights + PetEvents"]
  P --> W["RetentionManager (hourly / midnight): summarise days BEFORE today, purge details > 24 h"]
  W --> Y["daily_summaries"]
  Y --> Z["Dashboard snapshot (reads daily_summaries; today is never summarised)"]
```

### Connection status

| Link | Status | Evidence |
|---|---|---|
| Capture → change detection | **Working (historically)** | Database has 26 rows with `screen_changed=1` from 2026-12-17/18 |
| Change → OCR | **Working, but blocks the GUI** | Live probe: PaddleOCR 3.8 on cached PP-OCRv6 models gave correct text (confidence 0.98) but stalled the main thread 0.5–2.5 s per call (see §6) |
| OCR → privacy filter | **Working (unit-tested)**. Very aggressive: one word such as `pin`, `otp` or `password` anywhere on screen drops all text for that frame | `ocr.py` regex |
| Privacy → classification | **Working** | 13 `coding` and 2 `data_science` rows in the database. 23 of 38 rows are `unknown` |
| Classification → Ollama | **Wired; blocked by RAM headroom on this host** | Live probe succeeded (`qwen3:8b`, 17.9 s cold). App path requires `local_ai_enabled=True`, rules below threshold, and `model.size_bytes + 1 GiB <= available_system_memory_bytes()`. Host measured **0.78 GiB** free physical RAM, so classification silently skips Ollama (23/38 DB rows remain `unknown`). |
| Classification → database | **Working** | `update_classification` rows present |
| Database → daily summary | **Working for past days only** | `_enqueue_completed_days` uses `local_date < today`. Two summaries exist (2026-12-10, 2026-12-17) |
| Summary → Ollama recommendations | **Working (verified live)** | `app.py` wires `analytics_engine` + env-resolved settings into `build_summary_with_optional_ai()`; `SummaryPrompt.build()` receives pre-commit `analytics` directly. `LiveOllamaSummaryTests` passed (`9/9`, `35.36 s`). |
| Database → analytics | **Working (live + historical)** | Part 3 removed the summary-row requirement: prefers live observations when present, falls back to persisted/derived summaries after 24 h retention, returns `None` for empty days, and uses `paws_ai/taxonomy.py`. |
| Analytics → dashboard | **Working (async + live refresh)** | `observation_saved` and `classification_completed` trigger throttled (500 ms) `QThreadPool` refresh; displays live today (`source="live"`), `InferenceStatus`, and a collapsed diagnostics accordion on the Privacy page. |
| Memory / embeddings | **Missing** | No embedding, vector, or semantic-search code exists. The "Memory" page lists stored summaries and offers deletion |
| Intelligence → pet | **Wired (unit-tested)** | `pet_event_requested → PetWidget.dispatch_pet_event` |

## 5. AI provider architecture (updated Day 2 / Part 3 — 2026-12-20)

* **Provider-independent core (implemented in Part 3):**
  - `src/paws_ai/intelligence/providers/base.py`: `AIProvider` Protocol, `AIRequest`, `AIResponse`, `EmbeddingRequest`, `EmbeddingResponse`, `ProviderCapabilities`, `ProviderHealth`, `ModelInfo`, `TokenUsage`, `is_ai_provider()`, and normalized error hierarchy (`AIProviderError` subclasses including `PrivacyPolicyError`, `AuthenticationError`, `InsufficientResourceError`, `CapabilityNotSupportedError`, `RequestTimeoutError`, `RequestCancelledError`, `ModelNotFoundError`, `InvalidResponseError`, `ProviderUnavailableError`, `RateLimitError`).
  - `src/paws_ai/intelligence/providers/resources.py`: dynamic system RAM (`GlobalMemoryStatusEx`) + optional NVIDIA VRAM (`nvidia-smi`, soft-fail) detection, KV-cache overhead + 1 GiB OS reserve estimation, and `assess_local_model_suitability()` so 4 GB RAM PCs run cleanly on rules/analytics without local LLMs.
  - `src/paws_ai/core/credentials.py`: `CredentialStore` Protocol with `WindowsCredentialStore` (Win32 `advapi32` generic DPAPI vault, safe non-Windows import, zero plaintext fallback), `EnvCredentialStore` (`PAWS_<PROVIDER>_API_KEY`), `ChainedCredentialStore`, and `mask_credential()`.
  - `src/paws_ai/intelligence/providers/manager.py`: `AIProviderManager` + `ProviderPolicy` enforcing `local_only_mode=True` default, explicit cloud consent, no silent local→cloud fallback, credential checks, capability negotiation, resource checks, health checks, and explicit fallback routing.
* **Implemented adapters (updated Day 2 / Part 4 — 2026-12-20):**
  - `src/paws_ai/intelligence/providers/ollama.py::OllamaProvider` (`LocalAIProvider` alias): local loopback (`PAWS_OLLAMA_BASE_URL`, default `http://127.0.0.1:11434`), `/api/version`, `/api/tags`, `/api/ps`, `/api/chat`, `/api/embed`, `/api/delete`.
  - `src/paws_ai/intelligence/providers/openai_compat.py::OpenAICompatibleProvider`: reusable stdlib `http.client` adapter powering **OpenAI** (`api.openai.com/v1`), **NVIDIA NIM** (`integrate.api.nvidia.com/v1`), **LM Studio** (`127.0.0.1:1234/v1`), **llama.cpp** (`127.0.0.1:8080/v1`), and **custom OpenAI-compatible** endpoints (`127.0.0.1:8000/v1`), with HTTP `400`/`422` `response_format` graceful degradation and `TokenUsage` extraction.
  - `src/paws_ai/intelligence/providers/gemini.py::GeminiProvider`: dedicated Google Gemini REST adapter (`generativelanguage.googleapis.com/v1beta`) using `x-goog-api-key` header auth, `responseMimeType`, `usageMetadata`, `/models`, and `/embedContent` / `/batchEmbedContents`.
  - `src/paws_ai/intelligence/providers/registry.py`: `ProviderConfig`, `BUILTIN_PROVIDER_CONFIGS`, `build_provider_manager()`, `register_builtin_providers()`, and `test_provider_connection()`.
* **Configuration:** non-secret settings live in `Settings` (`PAWS_LOCAL_AI_*`, `PAWS_AI_PROVIDER`, `PAWS_AI_FALLBACK_PROVIDER`, `PAWS_AI_FALLBACK_MODEL`, `PAWS_LOCAL_ONLY`, `PAWS_CLOUD_CONSENT`, `PAWS_OLLAMA_BASE_URL`), `LocalAISettings`, and `LocalAISettingsStore` (QSettings). Secrets are read only through `CredentialStore`.
* `ActivityIntelligenceController` emits structured `InferenceStatus` via `inference_status_changed` (`disabled`, `unavailable`, `model_missing`, `insufficient_memory`, `ready`, `active`, `rate_limited`, `failed`), recording skip/failure/success counts and clear human-readable reasons (including required vs. available RAM GiB).
* `ActivityClassifier.from_model_response()` normalizes LLM variants (e.g., `"code_editor"`, `"administrative"`, `"web_browsing"`) via `paws_ai/core/taxonomy.py::parse_model_category()` while rejecting genuinely unsupported strings.
* Live probe (2026-12-20): Ollama `0.33.3` running with 6 models; `LiveOllamaSummaryTests` passed `9/9` in `36.22 s`. Host free RAM ranged `0.78–2.90 GiB`, so the conservative memory gate skips oversized models with `state="insufficient_memory"` and keeps rule-based classification active.

## 6. Threading, OCR isolation, and GUI responsiveness

### Before vs. After (Part 2 — 2026-12-20, `1600×900` frame, PaddleOCR 3.8.0)

Before Part 2, PaddleOCR ran inside the main Python process on `PawsActivityMonitor` and held the CPython GIL for seconds per call:

| Mode | Frame | Total OCR Time | Max Main-Thread / Qt Stall | Stalls > 250 ms |
|---|---|---|---|---|
| **Before** (in-process thread) | 1600×900 cold | ~56.6 s | **19,916 ms** | 5 |
| **Before** (in-process thread) | 1600×900 warm | ~51.4 s | **22,593 ms** | 5 (10 total) |
| **After** (`spawn` subprocess) | 1600×900 → 1280×720 PNG cold | 54.47 s | **34.2 ms** | **0** |
| **After** (`spawn` subprocess) | 1600×900 → 1280×720 PNG warm | 42.69 s | **34.2 ms** | **0** |

`SubprocessOCRRecognizer` enforces bounded IPC (`max_queue_size=2` for both request and result queues), drops stale frames on backpressure (in both parent and worker), compresses frames in RAM (`5,760,000 B` BGRA → `93,466 B` PNG, `61.6×` smaller), detects crashes/timeouts and restarts up to `max_restarts=3`, and exits automatically when the parent dies (Windows `OpenProcess(SYNCHRONIZE)` / `WaitForSingleObject` watchdog + `weakref.finalize`). `ActivityMonitoringController` emits `MonitoringHealth` via `status_changed` without logging sensitive content. See `docs/development/DAY1_HANDOFF.md`.

## 7. Persistence

* SQLite at `%LOCALAPPDATA%\PAWS AI\activity.sqlite3` (override: `PAWS_ACTIVITY_DATABASE`). Uses WAL with `PRAGMA synchronous = NORMAL` and `PRAGMA busy_timeout = 5000`. A new connection is opened for every call (`timeout=5.0`); read-only queries use `_connect(write=False)` without write-transaction overhead. Schema `user_version = 2`.
* Tables: `activity_observations` (detail rows, 24 h), `daily_summaries` (aggregate JSON payload, 40 days), `summary_jobs` (pending/running/completed/failed, with retry).
* Preferences: QSettings (registry) for pet, local AI, and retention.
* Screenshots are never written to disk. OCR text is stored in plain text in SQLite for up to 24 h.

## 8. Desktop pet

`PetWidget` is a frameless, translucent, always-on-top QWidget. It embeds `PetModelView` (QWebEngineView with WebGL),
which loads `web/scene.bundle.js` (Three.js) and `assets/pet/cat.glb` (CC0) from a loopback HTTP server thread.
`BehaviorController` drives movement and animation timers on the GUI thread. The only link to the core app is
`dispatch_pet_event(PetEvent)` from the intelligence controller. The pet does not read monitoring data directly.

## 9. Dashboard (redesigned Day 2 / Part 5 — 2026-12-20)

Replaced the former 2,819-line `DashboardWindow` monolith and duplicate component library with a cohesive modular architecture inspired by the minimalist off-white editorial reference:
* **`dashboard/themes/`** (`tokens.py`, `light.py`, `dark.py`): single authoritative design-token & QSS generator (`LIGHT_THEME` default + `DARK_THEME` toggle).
* **`dashboard/components/`** (`cards.py`, `metrics.py`, `charts.py`, `calendar_goals.py`, `navigation.py`): unified `SurfaceCard`, `DarkFocusCard`, `CollapsibleCard`, `StatusPill`, `BasisTag`, `MetricTile`, `HeroOverviewCard`, `PillBarTrendChart`, `CategoryBarChart` (`compact` + standard), `DailyUsageChart`, `MiniMonthCalendarCard`, `DailyGoalsCard`, `TopHeaderBar`, `FloatingNavRail`. (`dashboard/charts.py` kept as compatibility re-export.)
* **`dashboard/pages/`** (`overview.py`, `activity.py`, `insights.py`, `memory.py`, `pet_studio.py`, `privacy.py`): asymmetric 3-column bento Overview + dedicated views for Activity (zero OCR text), AI Insights (`Measured` / `Deterministic` / `AI` attribution), Memory, Pet Studio, and Privacy (collapsed diagnostics accordion).
* **`dashboard/goals.py`**: lightweight `DailyGoalStore` persisted in `QSettings` (zero SQLite schema change).
* **`dashboard/data.py` & `workers.py`**: privacy-safe view models computed off the GUI thread via `DashboardWorkerManager` (`throttle_ms=500`, coalescing, stale `request_id` rejection, zero GUI-thread SQLite reads).
* **Stabilization status (Day 2 / Part 6 — 2026-12-20):** `mypy src/paws_ai/dashboard` passes with **0 errors across 23 files** (no `Any` / `type: ignore`), `OverviewPage` reflows cleanly below `960 px` viewport width (`1440×900` & `1280×800` 3-column bento; `1024×680` 2-column + bottom Calendar/Goals row), and 9 real rendered screenshots (Light/Dark/Empty/Activity/Insights/Privacy) are visually verified. Full offline suite: **`307 passed, 2 skipped, 0 failed`**.

## 10. End-to-end workflow verification (Day 1 / Part 4 — 2026-12-20)

| Stage | Input → Output | Thread / Process | Error Handling & Recovery | Logging | Status |
|---|---|---|---|---|---|
| 1. Enable monitoring | User click → `set_enabled(True)` event | Qt GUI → `PawsActivityMonitor` | Non-blocking (`1.87 ms`); rejects on non-Windows; prevents duplicate worker thread | `stage=monitoring_enabled` | **Verified** |
| 2. Idle & foreground detection | Win32 APIs → `idle_seconds`, `WindowContext` | `PawsActivityMonitor` | Returns `None` if unavailable; backs off interval | `stage=idle_detection`, `foreground_detection` | **Verified live** (`Antigravity IDE.exe`) |
| 3. Pre-capture privacy exclusion | `WindowContext` → allow/exclude | `PawsActivityMonitor` | Lock screens, password managers, sensitive title substrings skipped before capture | `stage=privacy_exclusion` (no title) | **Verified** |
| 4. Screen capture & change gate | Window bounds → `CapturedFrame` (RAM) → `screen_changed` | `PawsActivityMonitor` | `MSS` RAM-only; `OpenCV` diff skips unchanged frames | `stage=capture`, `screen_change_detection` | **Verified live** (`1920×1080`) |
| 5. OCR subprocess | `1280×720` PNG → `(lines, scores)` | `PawsOCRWorker` (`spawn` child) | Bounded queue (`max=2`), stale drop, cancel `50 ms`, timeout/crash auto-restart (`max=3`), parent watchdog | `stage=ocr`, `ocr_worker_*`, `ocr_timeout`, `ocr_worker_crash` | **Verified live** (`34.2 ms` max Qt stall, `conf=0.995`) |
| 6. OCR privacy filter | Raw text → filtered text / suppressed flag | `PawsActivityMonitor` | Sensitive regex drops text and sets `ocr_suppressed_sensitive=True` (never sent to LLM) | Flag only (no text) | **Verified** |
| 7. SQLite persistence | `ActivityObservation` → row ID | `PawsActivityMonitor` | WAL mode, `busy_timeout=5000`, `synchronous=NORMAL`, schema v2 | `stage=sqlite_persistence` + `db_write_ms` | **Verified** |
| 8. Activity classification | `(id, obs)` → `ActivityClassification` | `PawsActivityIntelligence` daemon thread | Rule-first; bounded queue (`32`); cache; optional Ollama gated by RAM/rate-limit/suppression; `InferenceStatus` emitted | `stage=classification` + duration | **Verified** (rules + Ollama live probe) |
| 9. Productivity analytics | Live obs or persisted summary → `DailyAnalytics` | `QThreadPool` / summary thread | `_resolve_day_analytics()` prefers full summary over partially expired rows; returns `None` if empty | Deterministic, no PII | **Verified live DB** (fixed `2026-12-17`) |
| 10. Daily summary & AI insights | Day obs + `DailyAnalytics` → `daily_summaries` | `PawsActivityMonitor` maintenance | Pre-commit analytics passed to `SummaryPrompt`; `LocalAIError` retries (`RetentionManager`) or local fallback | `stage=daily_summary_generation` | **Verified live Ollama** (`9/9`) |
| 11. Dashboard live update | `observation_saved` / `classification_completed` / `status_changed` → UI | `QThreadPool` → Qt GUI | `500 ms` throttle, coalescing, monotonic `request_id` stale rejection, 0 GUI-thread DB reads | `dashboard stage=refresh` | **Verified E2E** |

*Note on partial retention expiry (Part 4 fix):* Because 24 h retention deletes `activity_observations` row-by-row, a completed day with a committed `daily_summaries` row can briefly have fewer remaining observation seconds than the full day. `_resolve_day_analytics()` in `paws_ai/analytics/engine.py` compares `sum(obs.duration_seconds)` against `summary.total_monitored_seconds` and uses the complete persisted summary whenever observations are partially expired.

## 11. Semantic memory architecture review (design only — not implemented)

* **Is a vector database justified?** **No.** At PAWS AI's scale (10–30 session abstracts/day + 1 daily summary/day ≈ 400–1,200 vectors over 40 days, `< 4 MB` as `float32` blobs), a dedicated vector DB (Chroma/Qdrant/FAISS) adds unjustified dependency weight, process overhead, and deletion-consistency risk.
* **Recommended future design (Day 2, opt-in):**
  - **What to embed:** Deduplicated *session summaries* (category, duration, sanitized app/project label, short redacted excerpt) and *daily summary abstracts* — never raw frame-by-frame OCR dumps or suppressed frames.
  - **Storage:** One SQLite table `memory_embeddings(id, source_type, source_date, content_hash UNIQUE, model_name, dim, vector_blob, expires_at_utc)` inside the existing `activity.sqlite3` (schema v3), enabling atomic `delete_day()` / `delete_all_data()` / expiration cascade with zero orphan vectors.
  - **Deduplication:** SHA-256 `content_hash` over normalized text skips unchanged/duplicate windows before calling the embedding model.
  - **Model & cost:** Prefer Ollama loopback `/api/embed` with `all-minilm` (~45 MB, 384-dim) or `nomic-embed-text` (~275 MB, 768-dim) gated by the same RAM headroom check. Brute-force NumPy cosine similarity over 1,000 × 768 `float32` vectors takes `< 0.5 ms` and `< 3 MB` RAM.
  - **Retrieval:** Optional read-only helper returning top-k historical days/sessions to ground weekly/daily AI recommendations and dashboard search, with strict opt-in toggle and explicit user deletion.

## 12. Verification baseline (2026-12-20, final Day 1 / Part 4)

* **Python tests (offline/sandbox):** `259 passed, 2 skipped, 1 failed` initial (`task-375`, test burst assertion) → fixed and re-verified (`test_end_to_end_monitoring_to_dashboard_workflow`: `1 passed in 8.15s`) → **260 passed, 2 skipped** offline (17 subtests passed). Skips are NOT counted as passes.
* **Live Ollama integration (`tests/integration/test_ai_summary.py`):** `9 passed` in `33.39 s`.
* **Live PaddleOCR subprocess test (`tests/integration/test_ocr_live.py`, Part 2):** `1 passed` in `126.96 s` (`max_qt_gap_ms=34.2`, `stalls_over_250ms=0`, `conf=0.995`).
* **JS renderer tests (`node --test paws_ai/rendering/test/*.test.js`):** `5/5 passed` in `224 ms`.
* **Real app startup/shutdown (`paws_ai.app.main()`):** `rc=0`, `elapsed_ms=2399.9`, `db_exists=True` (`QTWEBENGINE_DISABLE_SANDBOX=1`, offscreen).
* **Ruff (repo-wide):** `45` errors (`32 E501`, `6 UP042`, `2 SIM102`, `1 SIM117`, `1 UP047`, `1 C401`, `1 F401`, `1 B905`) + deprecated `pyproject.toml` keys.
* **MyPy (`mypy paws_ai`):** `120+` errors across `20` files (see `docs/architecture/TECHNICAL_DEBT.md`).
