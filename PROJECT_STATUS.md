# PAWS AI — Project Status

**Audit date:** 2026-12-20  
**Repository baseline:** branch `main`, single commit `49bf40f` (`Backup: initial repository state before standardization`) plus uncommitted changes from a prior standardization pass.  
**Pre-audit backups preserved:** `docs/archive/pre-audit-2026-12-20/` and `assets/pet_candidates/production-backup/`.

> This status reflects **only directly verified code, runtime probes, database aggregate stats, and tool output** from 2026-12-20. Earlier documentation contained inaccurate claims (for example, listing non-existent `paws_ai/pet/`, `paws_ai/platform/`, and `paws_ai/utils/logging.py` packages, and claiming the classification pipeline defaulted to `qwen3:0.6b`).

---

## 1. Executive Summary

PAWS AI is a single-process Python 3.12 / PySide6 Windows desktop companion combining a Three.js 3D pet (`cat.glb`), opt-in screen monitoring (Win32 + MSS + OpenCV + PaddleOCR), rule-first activity classification with optional local Ollama inference, SQLite persistence with retention, analytics, and a 6-page dashboard.

The codebase now passes **260 offline Python tests (2 skipped, 0 failed)** plus **both live integration suites** (`test_ai_summary.py` **`9/9`**, `test_ocr_live.py` **`1/1`**), **5/5 JS renderer tests**, and **real application startup/shutdown (`rc=0`)**.

**Day 1 complete (2026-12-20):**
- **Part 2:** Isolated PaddleOCR in a Windows `spawn` subprocess (`paws_ai/monitoring/ocr_worker.py`, max Qt stall cut from **22,593 ms → 34.2 ms**, **0 stalls > 250 ms**, `61.6×` smaller `1280×720` PNG IPC), moved dashboard reads onto `QThreadPool`, added `MonitoringHealth`, and tuned SQLite WAL.
- **Part 3:** Created authoritative `paws_ai/taxonomy.py`, fixed live today analytics (`source="live"`), persisted full analytics inside `daily_summaries`, wired `analytics_engine` + env-var precedence (`PAWS_LOCAL_AI_ENABLED`, `PAWS_ACTIVITY_INSIGHTS_ENABLED`, `PAWS_LOCAL_AI_MODEL`) into summary/intelligence controllers, added `InferenceStatus`, connected throttled live dashboard refresh, and added a collapsed diagnostics accordion on the Privacy page.
- **Part 4:** Validated full 11-stage E2E workflow, real Win32 capture (`1920×1080`), worker lifecycle/shutdown, real data quality (`38` live DB rows), semantic memory design review, and Day 2 roadmap. **Fixed one partial-retention-expiry bug** discovered during live DB inspection (`2026-12-17` now returns its full **`494.8 s` active / `247.3 s` productive** summary instead of `73.3 s` remaining observations).

See [docs/development/DAY1_HANDOFF.md](docs/development/DAY1_HANDOFF.md) and [docs/architecture/TECHNICAL_DEBT.md](docs/architecture/TECHNICAL_DEBT.md).

**Remaining items (Day 2 scope):**

1. **Dashboard consolidation & redesign** — `DashboardWindow` (`window.py`, 2,822 lines) mixes two competing component libraries and holds 63 of 120+ MyPy errors.
2. **Real classification quality (`23/38` `unknown` in live DB)** — expand rule tables, evaluate `qwen3:0.6b` as default lightweight model, and handle low free RAM (`0.78–2.90 GiB` observed).
3. **Warm CPU OCR latency (~42.7 s on `1280×720`)** — non-blocking in subprocess; candidate for mobile model/ROI/GPU acceleration.
4. **Opt-in semantic memory (SQLite + NumPy cosine similarity)** — designed in `SYSTEM_ARCHITECTURE.md §11`; no vector DB needed.
5. **AI provider protocol abstraction, Ruff (45 errors) / MyPy (120+ errors) cleanup, `LICENSE` file, and clean git baseline.**

---

## Day 2 / Part 1 Audit Completed (2026-12-20, Read-Only)

Zero source, test, config, or DB files modified. Completed architecture & planning docs:
- [docs/architecture/DAY2_ARCHITECTURE_PLAN.md](docs/architecture/DAY2_ARCHITECTURE_PLAN.md) — adapted `src/paws_ai/` layout, 49-module migration map, asset/packaging risks, phased roadmap.
- [docs/architecture/REPOSITORY_CLEANUP_REPORT.md](docs/architecture/REPOSITORY_CLEANUP_REPORT.md) — full inventory, unused/duplicate audit, archive/keep lists, engineering standards review.
- [docs/architecture/AI_PROVIDER_DESIGN.md](docs/architecture/AI_PROVIDER_DESIGN.md) — universal `AIProvider` Protocol (cloud + local), capability negotiation, 4 GB–32 GB+ resource strategy, Win32 DPAPI credentials, privacy & cloud-consent design.

**Recommended Day 2 Part 2:** Commit Day 1 baseline, add `LICENSE` and `core/paths.py`, execute `src/paws_ai/` layout migration + `pyproject.toml` packaging fixes, and re-verify all tests before adding `AIProviderManager`.

---

## Day 2 / Part 2 Migration Completed (2026-12-20)

- **Git checkpoint committed:** `2dd5dd7` (Day 1 baseline preserved safely before moving any file).
- **Package layout migrated:** all `49` original modules moved via `git mv` into `src/paws_ai/` (`app/`, `core/`, `monitoring/{capture,ocr,privacy}/`, `storage/`, `intelligence/{analytics,classification,providers,summaries}/`, `dashboard/`, `pet/rendering/`). `59/59` import cleanly, **`0` top-level cycles**, `storage/database.py` cleanly separated from `build_daily_summary()`.
- **Centralized paths:** added `src/paws_ai/core/paths.py` (`+4` tests in `tests/unit/test_paths.py`).
- **Packaging & wheel verified:** `paws_ai-0.1.0-py3-none-any.whl` (`923 KB`, `72` entries) bundles `web/` + `assets/pet/cat.glb` + `LICENSE.txt`, excludes `pet_candidates`/`monkey_idle`/`node_modules`; `paws-ai` gui-script installed; isolated wheel resource check passed.
- **Validation:** **`264 passed, 2 skipped, 0 failed`** offline; live OCR `spawn` **`1/1`** (`max_qt_gap_ms=34.8`, `stalls=0`); live Ollama **`9/9`**; JS **`5/5`**; app startup **`rc=0`**; existing DB `user_version=2` unchanged.
- **Archived:** `5` historical audit docs moved to `docs/archive/`. Root `LICENSE` left pending owner approval.
- See [docs/architecture/DAY2_PART2_MIGRATION_REPORT.md](docs/architecture/DAY2_PART2_MIGRATION_REPORT.md).

---

## Day 2 / Part 3 Provider Core Completed (2026-12-20)

- **Git checkpoint committed:** `ac8cd56` (Day 2 Part 2 `src/` package migration preserved cleanly before Part 3 edits).
- **Provider contracts & manager:** added `src/paws_ai/intelligence/providers/base.py` (`AIProvider` Protocol, request/response/capability/health/embedding dataclasses, normalized error hierarchy), `resources.py` (dynamic RAM + optional `nvidia-smi` VRAM assessment, KV-cache + 1 GiB reserve, safe 4 GB/8 GB/16 GB+ & unknown-size handling), `manager.py` (`AIProviderManager` enforcing `local_only_mode=True`, explicit cloud consent, no silent local→cloud fallback, capability & resource checks), and `src/paws_ai/core/credentials.py` (`CredentialStore` Protocol, Win32 DPAPI `WindowsCredentialStore`, `EnvCredentialStore`, `ChainedCredentialStore`, masking, zero plaintext fallback).
- **Ollama refactored:** `src/paws_ai/intelligence/providers/ollama.py` implements `AIProvider` (`OllamaProvider`, `/api/embed`, configurable `host`/`port`/`base_url`) with 100% backwards compatibility (`LocalAIProvider` alias, `LocalAIError(AIProviderError)`, `chat_json()`, `check_runtime()`, `delete_model()`).
- **Config & callers wired:** non-secret provider policy fields added to `Settings`, `LocalAISettings`, `LocalAISettingsStore` (never secrets!), `bootstrap.py`, `service.py`, `summaries/builder.py`, and `.env.example`.
- **Validation:** **`287 passed, 2 skipped, 0 failed`** offline (`+23` new Part 3 tests, `17` subtests); live Ollama **`9/9`**; JS **`5/5`**; Ruff on all Part 3 files **`All checks passed!` (0 errors)**; startup/shutdown **`rc=0`**; live DB (`user_version=2`, `38` obs, `2` summaries) unchanged.
- **Not yet implemented (strict boundary):** OpenAI, Gemini, NVIDIA, LM Studio, llama.cpp adapters, dashboard redesign, semantic memory.
- See [docs/architecture/DAY2_PART3_PROVIDER_CORE_REPORT.md](docs/architecture/DAY2_PART3_PROVIDER_CORE_REPORT.md).

---

## Day 2 / Part 4 Cloud & Local Provider Adapters Completed (2026-12-20)

- **Git checkpoint committed:** `01ef0d3` (Day 2 Part 3 provider core preserved cleanly; external deletion of `assets/monkey/monkey_idle.png` intentionally left unstaged).
- **Adapters implemented:**
  - `src/paws_ai/intelligence/providers/openai_compat.py` — reusable stdlib `http.client` adapter covering **OpenAI**, **NVIDIA NIM**, **LM Studio**, **llama.cpp**, and **custom OpenAI-compatible** endpoints (with HTTP 400/422 `response_format` graceful degradation, fenced JSON fallback, usage extraction, and normalized errors).
  - `src/paws_ai/intelligence/providers/gemini.py` — dedicated **Google Gemini** REST adapter (`x-goog-api-key` header auth, `responseMimeType`, `usageMetadata`, `/models`, `/embedContent` / `batchEmbedContents`).
  - `src/paws_ai/intelligence/providers/registry.py` — `ProviderConfig`, `BUILTIN_PROVIDER_CONFIGS`, `build_provider_manager()`, `register_builtin_providers()`, `test_provider_connection()`.
- **Settings & pipeline integration:** updated `core/config.py`, `intelligence/settings.py`, `intelligence/settings_store.py`, `intelligence/service.py`, `intelligence/settings_dialog.py` (provider selector, editable model, endpoint URL, password-masked API key input always empty on reopen, `Clear` button, `local_only_mode` + `cloud_consent` never mutated on switch, fallback controls, connection test), `app/bootstrap.py`, and `.env.example`.
- **Validation:** provider core + adapter suite **`33/33 passed`**; live Ollama **`9/9`**; JS **`5/5`**; Ruff on all Part 4 files **`All checks passed!` (0 errors)**; startup/shutdown **`rc=0`**; live DB (`user_version=2`, `38` obs, `2` summaries) unchanged. Full offline suite showed 1 pre-existing external failure (`PetWidgetTests::test_character_asset_has_transparent_background_and_opaque_subject` due to externally deleted `assets/monkey/monkey_idle.png`).
- **Not yet implemented (strict boundary):** semantic memory/embeddings storage, dashboard visual redesign, new DB schema, auto model download, auto cloud fallback.
- See [docs/architecture/DAY2_PART4_PROVIDER_ADAPTERS_REPORT.md](docs/architecture/DAY2_PART4_PROVIDER_ADAPTERS_REPORT.md).

---

## Day 2 / Part 5 Premium Productivity Dashboard Completed (2026-12-20)

- **Git checkpoint committed:** `fb71451` (Day 2 Part 4 cloud & local provider adapters preserved cleanly; external `assets/monkey/monkey_idle.png` deletion left unstaged).
- **Monolith replaced with modular package:** replaced 2,819-line `window.py` + legacy `components.py` with lean coordinator `window.py` + `themes/{tokens,light,dark}.py` + `components/{cards,metrics,charts,calendar_goals,navigation}.py` + `pages/{overview,activity,insights,memory,pet_studio,privacy}.py` + `goals.py` (`QSettings` persistence, zero SQLite schema changes) + enhanced privacy-safe `data.py` & async `workers.py`.
- **Reference visual translation:** off-white canvas (`#F2F3F5`), `24px` white rounded cards, crisp black/white pill controls, dark `FocusSession` card (no OCR text), clipped capsule-pill 7-day trend chart with dashed missing-data markers, interactive `MiniMonthCalendarCard`, `DailyGoalsCard`, Light & Dark themes.
- **Visual inspection performed:** rendered & inspected 7 real screenshots (`1440×900` Light/Dark/Empty/Activity/Insights/Privacy + `1024×680` Compact) using Windows `Segoe UI`; fixed horizontal overflow, dark contrast, chart clipping, widget ghosting, compact label clipping, and Qt `&` mnemonic escaping.
- **Validation:** full offline suite **`300 passed, 2 skipped, 1 failed`** (`17` subtests; only failure is externally deleted `assets/monkey/monkey_idle.png`); JS **`5/5`**; Ruff on all Part 5 files **`All checks passed!` (0 errors)**; MyPy `dashboard/` reduced from **`63+` (`window.py` alone) → `24` minor errors across 23 files**; startup/shutdown **`rc=0`**; live DB (`user_version=2`, `38` obs, `2` summaries) unchanged.
- See [docs/architecture/DAY2_PART5_DASHBOARD_REPORT.md](docs/architecture/DAY2_PART5_DASHBOARD_REPORT.md).

---

## Day 2 / Part 6 Dashboard Stabilization Completed (2026-12-20)

- **Git checkpoint committed:** `2ad0fb6` (Day 2 Part 5 modular editorial dashboard preserved cleanly; external `assets/monkey/monkey_idle.png` deletion investigated separately).
- **Obsolete asset test resolved (`BUG-003`):** verified zero production references to `monkey_idle.png` (`assets/monkey/` no longer exists; `monkey.glb` no longer tracked; production uses CC0 `assets/pet/cat.glb` + `LICENSE.txt`). Replaced obsolete PNG test in `tests/unit/test_pet_widget.py` with 2 tests validating `cat.glb`, glTF header, CC0 license, and frameless translucent 3D `PetWidget` (**20/20 passed**).
- **Dashboard type safety:** eliminated all **`24 → 0` MyPy errors** across `8` files (`23` dashboard source files clean; zero blanket `Any`, zero `type: ignore`).
- **Responsive & visual verification:** added `< 960 px` viewport breakpoint on `OverviewPage` (3-column bento at `1440×900` & `1280×800`; 2-column + bottom Calendar/Daily Plan row at `1024×680`), non-truncating header status pills, compact chart bar labels (`slot < 44 px`), unclipped `Mo`–`Su` calendar, balanced `ActivityPage` tables (`App` header), and crisp universal glyphs (`●`/`○`, `+`/`−`). Visually verified **9 rendered screenshots** (Light/Dark/Empty/Activity/Insights/Privacy).
- **Stabilization tests:** added 5 end-to-end integration tests in `tests/integration/test_dashboard_redesign.py` (**9/9 passed**).
- **Validation:** full offline Python suite **`307 passed, 2 skipped, 0 failed`** (`17` subtests); dashboard **`38/38`**; analytics & store **`70/70`** (verifying `BUG-001`); providers **`33/33`**; OCR & monitoring **`54/54`**; live Ollama **`9/9`**; JS **`5/5`**; Ruff (13 changed files) **`All checks passed!`**; MyPy `dashboard/` **`0 errors`**; startup/shutdown **`rc=0`**; live DB (`user_version=2`, `38` obs, `2` summaries) untouched.
- See [docs/architecture/DAY2_PART6_STABILIZATION_REPORT.md](docs/architecture/DAY2_PART6_STABILIZATION_REPORT.md).

---

## Day 2 / Part 7 Semantic Memory Completed (2026-12-20)

- **Git checkpoint committed:** `18f1383` (Day 2 Part 6 dashboard stabilization + final removal of `assets/monkey/monkey_idle.png`).
- **Modular semantic memory subsystem:** added `src/paws_ai/intelligence/memory/` (`models`, `deduplication`, `summarization`, `embeddings`, `repository`, `retrieval`, `retention`, `service`, `__init__`), strictly **opt-in** (`PAWS_SEMANTIC_MEMORY_ENABLED=0`), zero raw OCR/screenshots, zero auto-downloads, zero separate vector DB.
- **SQLite schema v2 → v3:** added `memory_embeddings` table (compact little-endian `float32` BLOB, SHA-256 `content_hash`, 4 indexes) with transactional cascade deletion in `delete_day()`, `delete_all_data()`, `delete_expired_summaries()`, and `RetentionManager.run()` (`MaintenanceReport.memories_deleted`).
- **Provider & privacy integration:** uses `AIProviderManager` for embeddings across local/cloud providers while enforcing `local_only_mode`, `cloud_consent_granted`, credentials, installed-model checks, and RAM suitability, falling back cleanly to `keyword_fallback`.
- **Context-aware intelligence & UI:** wired optional `historical_memory_context` into `SummaryPrompt.build()`, `"Memory"` basis insights into `DashboardData`, and opt-in Memory page controls (checkbox, status, provider/model, table, single delete, Clear All) loaded off the GUI thread.
- **Benchmarks (`numpy 1.26.4`):** `400×384` `63.95 ms` / `964 KB`; `400×768` `100.92 ms` / `1.72 MB`; `1,200×384` `185.30 ms` / `2.69 MB`; `1,200×768` `296.32 ms` / `5.04 MB`; constrained 4 GB RAM degrades cleanly to `keyword_fallback`.
- **Validation:** full offline Python suite **`325 passed, 2 skipped, 0 failed`** (`17` subtests); new semantic memory suite **`18/18`**; live Ollama **`9/9`**; JS **`5/5`**; Ruff (25 Part 7 files) **`All checks passed!`**; MyPy (`memory` + `dashboard`) **`0 errors / 32 files`**; startup/shutdown **`rc=0`** (`user_version=3` on temp DB); live DB (`user_version=2`, `38` obs, `2` summaries) untouched.
- See [docs/architecture/DAY2_PART7_SEMANTIC_MEMORY_REPORT.md](docs/architecture/DAY2_PART7_SEMANTIC_MEMORY_REPORT.md).

---

## 2. Actual Architecture (As Built)

Single Python 3.12 process (`python -m paws_ai` → `paws_ai/__main__.py` → `paws_ai.app.main`) with:

- **Top-level (`paws_ai/`):** `app.py` (composition root), `config.py` (`PAWS_*` env vars), `tray.py`, `hotkeys.py`, `pet_widget.py`, `behavior.py`, `pet_events.py`, `pet_preferences.py`, `pet_preferences_store.py`, `retention_settings.py`, `settings_dialog.py`.
- **Rendering (`paws_ai/rendering/`):** `renderer.py` (`PetModelView` using `QWebEngineView` + loopback HTTP server) + Three.js bundle (`web/scene.js` → `web/scene.bundle.js` via esbuild) loading `assets/pet/cat.glb`.
- **Monitoring (`paws_ai/monitoring/`):** `service.py` (`ActivityMonitoringController` + `status_changed` signal), `pipeline.py` (`ActivityPipeline`), `windows.py`, `idle.py`, `capture.py` (MSS, RAM-only), `vision.py` (OpenCV change diff), `ocr_worker.py` (dedicated `spawn` OCR subprocess with `1280×720` in-RAM PNG preprocessing, bounded queues, crash/timeout recovery, orphan prevention), `ocr.py` (`OCRProcessor` + legacy `PaddleOCRRecognizer` + sensitive regex suppression), `exclusions.py`, `scheduler.py`, `database.py` (SQLite WAL, schema v2, `busy_timeout=5000`, `synchronous=NORMAL`, read-only `_connect(write=False)`), `retention.py`, `diagnostics.py`, `models.py` (`MonitoringHealth`).
- **Intelligence (`paws_ai/intelligence/`):** `service.py` (`ActivityIntelligenceController`), `classifier.py`, `provider.py` (`LocalAIProvider` → `127.0.0.1:11434` only), `analyzer.py`, `summary.py`, `settings.py`, `settings_store.py`, `settings_dialog.py`, `models.py`.
- **Analytics (`paws_ai/analytics/`):** `engine.py` (`AnalyticsEngine`, `compute_daily_analytics`, `compute_rolling_history`).
- **Dashboard (`paws_ai/dashboard/`):** `window.py` (2,644 lines / 103 KB), `components.py`, `charts.py`, `data.py`, `workers.py`.

See [docs/architecture/SYSTEM_ARCHITECTURE.md](docs/architecture/SYSTEM_ARCHITECTURE.md) for diagrams and threading details, and [docs/architecture/REPOSITORY_AUDIT.md](docs/architecture/REPOSITORY_AUDIT.md) for the full module/config/dependency audit.

---

## 3. Data Flow Status Matrix

| Pipeline Link | Status | Verified Evidence |
|---|---|---|
| Screen capture → Change detection | **Working** | Live DB has 26 rows with `screen_changed=1` from 2026-12-17/18 |
| Change detection → OCR | **Working (subprocess-isolated)** | Part 2 moved PaddleOCR 3.8.0 into a `spawn` subprocess (`PawsOCRWorker`) with `1280×720` in-RAM PNG downscaling (`61.6×` smaller IPC). Live `1600×900` benchmark: 22/22 lines, conf **0.995**, cold `54.47 s`, warm `42.69 s`, **max Qt stall `34.2 ms`, `0` stalls > 250 ms** (down from `22,593 ms` / `10` stalls). |
| OCR → Privacy filter | **Working (aggressive)** | Regex drops **all** OCR text for a frame on any single keyword match (`password`, `pin`, `otp`, etc.); unit-tested; 0 suppressed rows in current live DB |
| Privacy filter → Rule classification | **Working** | DB has `coding` (13), `data_science` (2), `unknown` (23) |
| Rule fallback → Ollama classification | **Wired / blocked on host** | `LocalAIProvider.chat_json("qwen3:8b", ...)` works live (17.89 s cold), but 0.78 GiB free RAM fails `_has_memory_headroom()` |
| Classification → SQLite | **Working** | Schema v2 `activity_observations` updated via `update_classification()` |
| Database → Daily summaries | **Working (persists analytics)** | Part 3 persists `productive_seconds`, `unproductive_seconds`, `neutral_seconds`, `work_sessions`, `context_switch_count`, `context_switches`, `idle_periods`, `productivity_trend`, `distraction_score`, `peak_productive_hour`, and `most_productive_category` in `payload_json`. |
| Daily summary → Ollama recommendations | **Working (verified live)** | `app.py` now wires `analytics_engine` + env-resolved settings into `build_summary_with_optional_ai()`; `SummaryPrompt.build()` receives pre-commit `analytics` directly. `LiveOllamaSummaryTests` passed (`9/9` in `35.36 s`). |
| SQLite → Analytics engine | **Working (live + historical)** | Part 3 decoupled `AnalyticsEngine` from `daily_summaries`: prefers live observations when present, falls back to persisted/derived summaries after 24 h purge, returns `None` for empty days, and uses `paws_ai/taxonomy.py`. |
| Analytics → Dashboard | **Working (async + live refresh)** | Part 3 connected `observation_saved` and `classification_completed` to throttled (500 ms) `QThreadPool` refresh, displays live today data (`source="live"`), shows `InferenceStatus`, and adds a collapsed `System & Monitoring Diagnostics` accordion on the Privacy page. |
| Contextual memory / embeddings | **Missing** | Zero embedding, vector store, cosine similarity, or `/api/embeddings` code in `paws_ai/` |
| Intelligence → 3D Desktop Pet | **Wired (unit-tested)** | `pet_event_requested` → `PetWidget.dispatch_pet_event`; pet renders `cat.glb` via Three.js/WebEngine |

---

## 4. Working vs. Broken vs. Missing Features

### Working
- 3D pet widget with Three.js / WebGL rendering (`assets/pet/cat.glb`, CC0 1.0 cleared), behavior state machine, tray menu, and global hotkeys (`<ctrl>+<alt>+p` / `<ctrl>+<alt>+q`).
- Opt-in monitoring lifecycle, Win32 foreground window & idle detection, pre-capture exclusion policy, MSS RAM-only capture, OpenCV change detection, adaptive capture scheduler.
- Real PaddleOCR 3.8.0 inference on cached `PP-OCRv6_medium_det` / `PP-OCRv6_medium_rec` models.
- SQLite v2 persistence (WAL mode), retention manager with retry/failed job states, explicit day/all-data deletion.
- Rule-based activity classification and strict Ollama JSON validation (`LocalAIProvider` loopback-only).
- Live Ollama `0.33.3` connectivity and schema-valid daily summary recommendation generation.
- QSettings persistence for pet, local AI, and retention preferences.

### Broken or Degraded
- **GUI freezing when monitoring is enabled** (PaddleOCR GIL starvation up to 22.6 s per stall + secondary GUI-thread DB reads).
- **Dashboard never displays today's productivity** (`daily_summaries` only generated for `local_date < today`, and `AnalyticsEngine` refuses to compute without a summary).
- **Historical productivity erases after 24 h** (`build_daily_summary()` omits analytics fields from `payload_json`).
- **Summary-time analytics never sent to AI** (`app.py:88-91` omits `analytics_engine`; `SummaryPrompt.build()` queries `get_analytics_for_date()` before commit).
- **Category taxonomy drift** (`ActivityCategory.ADMINISTRATION` = `"administration"` vs `engine.py`'s `"administrative"`, plus 6 unemitted categories in `engine.py`).
- **Env vars silently ignored**: `PAWS_LOCAL_AI_ENABLED` and `PAWS_ACTIVITY_INSIGHTS_ENABLED` are parsed in `config.py` / listed in `.env.example`, but `app.py` only reads QSettings via `LocalAISettingsStore`.
- **Dashboard UI architecture**: 2,644-line monolith combining two component systems, monkey-patched methods, unused background workers, and no live refresh timer.
- **Strict AI category validation**: valid-looking LLM outputs like `"code_editor"` are rejected unless matching `ActivityCategory` enum values, dropping back to rules (observed in live probe).
- **Static checks failing**: 32 Ruff errors (plus deprecated `pyproject.toml` lint keys) and 80 MyPy errors across 15 files.

### Missing
- Subprocess/worker-process isolation for OCR inference.
- Embeddings, vector storage, similarity search, and contextual memory (Dashboard "Memory" page only lists/deletes summaries).
- Provider abstraction layer (no cloud providers, no API key handling, no OpenLLM/NVIDIA integration).
- Real-time/incremental today aggregation and dashboard live updates (`observation_saved` / `classification_completed`).
- Root `LICENSE` file (despite `license = {text = "MIT"}` in `pyproject.toml`).
- `CLAUDE.md` project instructions file.
- Asset provenance for `assets/monkey/monkey_idle.png` (do not ship).

---

## 5. Known Problem Investigation Summary

### GUI Freezing Repair (Part 2 — Verified 2026-12-20)
Root cause: in-process PaddleOCR held the CPython GIL on `PawsActivityMonitor` (up to **22,593 ms** single stall on `1600×900`), compounded by synchronous `timeline()` and `get_analytics_for_date()` calls inside `DashboardWindow._refresh_activity()` and `_refresh_ai()`.

**Verified Before vs. After (`1600×900` synthetic code frame, PaddleOCR 3.8.0):**

| Metric | Before (In-Process Thread) | After (`spawn` Subprocess + `1280×720` PNG) |
|---|---|---|
| Max single GUI / main-thread stall | **22,593 ms** | **34.2 ms** (~660× lower) |
| Stalls > 250 ms (2 frames) | **10** | **0** |
| Cold OCR time | ~56.6 s | 54.47 s |
| Warm OCR time | ~51.4 s | 42.69 s (~17% faster) |
| Mean OCR confidence | ~0.99 | **0.995** (22/22 lines) |
| IPC frame payload | 5,760,000 B (raw BGRA) | 93,466 B (`61.6×` smaller) |
| GUI-thread DB reads on `_on_monitoring_changed()` | 3 (`timeline` + 2× `analytics`) | **0** |

### AI Provider Status
- **Single provider:** `LocalAIProvider` (`paws_ai/intelligence/provider.py`), hardcoded to `http://127.0.0.1:11434`.
- **Ollama runtime (verified 2026-12-20):** v`0.33.3` running with 6 models: `qwen3:0.6b` (522 MB), `qwen3:8b` (5.2 GB), `gemma4:latest` (9.6 GB), `qwen2.5-coder:7b` (4.7 GB), `qwen3:14b` (9.3 GB), `qwen3-coder:30b` (18 GB).
- **Defaults:** `local_ai_enabled=False`, `model_name="qwen3:8b"`, 60 s inference interval, 0.7 confidence threshold (stored in QSettings).
- **Live probes:** `chat_json("qwen3:8b", ...)` returned valid JSON in 17.89 s cold (returned `"code_editor"`, not a valid `ActivityCategory`). `LiveOllamaSummaryTests` passed in 34.66 s.
- **Host RAM blocker:** `available_system_memory_bytes()` returned **0.78 GiB** free, failing `_has_memory_headroom()` (`model.size_bytes + 1 GiB`).

---

## 6. Verification & Quality Status (2026-12-20)

| Check | Result | Notes |
|---|---|---|
| Python tests (offline/sandbox, final Day 1) | **260 passed, 2 skipped, 0 failed** (17 subtests) | Skips (`LiveOllamaSummaryTests`, `LiveSubprocessPaddleOCRTests`) are NOT counted as passes |
| Live Ollama integration (`tests/integration/test_ai_summary.py`) | **9 passed** in 33.39 s | Verified against live Ollama 0.33.3 (free RAM `2.90 GiB` during check) |
| Live PaddleOCR subprocess test (`test_ocr_live.py`, Part 2) | **1 passed** in 126.96 s | `max_qt_gap_ms=34.2`, `stalls_over_250ms=0`, `conf=0.995` |
| Live DB read-only validation (`%LOCALAPPDATA%\PAWS AI\activity.sqlite3`) | **Verified** | `2026-12-10`: `6,214.2 s` prod; `2026-12-17`: `247.3 s` prod (partial-expiry fix); `2026-12-18`: `1,174.1 s` live prod; `2026-12-20`: `None` |
| Real app startup & shutdown (`paws_ai.app.main()`) | **`rc=0`** in 2.40 s | `sqlite_initialize`, `retention_recovery`, `worker_shutdown`, `db_exists=True` (`QTWEBENGINE_DISABLE_SANDBOX=1`, offscreen) |
| JS renderer tests (`node --test`) | **5 passed** in 224 ms | Animation controller + camera framing |
| Ruff (`ruff check .`) | **45 errors** | `32 E501`, `6 UP042`, `2 SIM102`, `1 SIM117`, `1 UP047`, `1 C401`, `1 F401`, `1 B905` + deprecated `pyproject.toml` keys |
| MyPy (`mypy paws_ai`) | **120+ errors** in 20 files | `window.py` (63), `charts.py` (10), `renderer.py` (8), others (see `TECHNICAL_DEBT.md`) |
| Live SQLite DB (`%LOCALAPPDATA%\PAWS AI\activity.sqlite3`) | 90 KB, WAL, schema v2 | 38 obs (2026-12-17/18), 26 with OCR (avg conf 0.908), 0 suppressed, 23 `unknown`, 13 `coding`, 2 `data_science`, 2 completed summaries |

---

## 7. Highest-Priority Risks

1. **Unusable desktop responsiveness under real OCR** — 22.6 s GIL freezes make monitoring appear hung.
2. **Broken core value proposition (blank today view & vanishing historical analytics)** — users see "No data yet" even while monitored.
3. **Silent AI inactivity** — memory gate + ignored env vars + strict enum rejection leave 60% of real observations `unknown` (23/38).
4. **Test blind spot** — all OCR/capture tests mock `paddleocr` and `mss`, so real CPU/GIL/UI stalls never fail CI.
5. **Uncommitted repo state** — large pending refactor (22 modified tracked files, 17 deleted root tests replaced by 19 untracked tests) sits uncommitted on top of `49bf40f`.

---

## 8. Recommended Implementation Order (Part 2 Roadmap)

1. **Stabilize git baseline:** commit or snapshot the current reorganized working tree before making code edits.
2. **Isolate OCR in a worker subprocess** (e.g., `multiprocessing` / persistent helper process with bounded frame resizing & queue backpressure) and add a non-mocked responsiveness test / timeout budget.
3. **Fix the analytics & summary pipeline:** allow live analytics for today without a `daily_summaries` row; persist productivity/session/distraction metrics inside `daily_summaries.payload_json`; pass `analytics_engine` into summary generation (computing from observations directly); unify `ActivityCategory` taxonomy across classifier and analytics.
4. **Wire dashboard async + live updates:** move `_refresh_activity` DB calls onto `workers.py`, add throttled live refresh on `observation_saved` / `classification_completed`, and remove synchronous SQLite reads from the GUI thread.
5. **Refactor & polish the dashboard:** consolidate the two component systems (`window.py` vs `components.py`), remove monkey-patching, clear MyPy/Ruff errors, and upgrade visual quality.
6. **Clarify AI provider & config architecture:** reconcile `PAWS_*` env vars with QSettings, add an explicit provider interface (Ollama default + optional local/cloud adapter), harden classification prompting/mapping so valid model outputs map cleanly to `ActivityCategory`, and surface clear UI feedback when memory headroom skips inference.
7. **Design contextual memory & embeddings:** only after pipeline/analytics are reliable — select a local embedding model (e.g., via Ollama `/api/embeddings`) and add opt-in semantic storage with strict retention/privacy controls.
