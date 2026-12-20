# Repository Audit — PAWS AI

**Audit date:** 2026-12-20  
**Scope:** Read-only architectural and repository audit prior to Part 2 implementation. No source code, tests, user configurations, or backups were modified or deleted.  
**Pre-audit backups preserved:** `docs/archive/pre-audit-2026-12-20/` and `assets/pet_candidates/production-backup/`.

---

## 1. Repository & Git Working-Tree Status

- **Branch:** `main` (no stashes).
- **HEAD commit:** `49bf40f` — `Backup: initial repository state before standardization` (126 tracked files).
- **Uncommitted working-tree state (pre-existing before this audit):**
  - 22 tracked files modified (`.github/workflows/ci.yml`, `PROJECT_STATUS.md`, `requirements-monitoring.txt`, and 19 files under `paws_ai/`).
  - 17 tracked root test files deleted (`tests/test_*.py`).
  - 19 untracked reorganized test files under `tests/unit/`, `tests/integration/`, and `tests/e2e/`.
  - Untracked config/docs: `pyproject.toml`, `.env.example`, `docs/architecture/SYSTEM_ARCHITECTURE.md`, `docs/development/DEVELOPMENT_SETUP.md`, `docs/development/TEST_STRATEGY.md`, `docs/privacy/PRIVACY_MODEL.md`.
- **Tooling configs discovered:**
  - `.claude/settings.local.json` — 4 allow rules (`git --version`, PowerShell echo check, `claude doctor *`, `Get-Process *`).
  - `.continue/agents/new-config.yaml` — present.
  - **No `CLAUDE.md`** exists in the repository.
- **Top-level layout:** `assets/`, `docs/`, `memory/`, `paws_ai/`, `tests/`, `.github/`, `.claude/`, `.continue/`, `.venv/` plus root markdown docs (`README.md`, `PROJECT_STATUS.md`, `AUDIT_SUMMARY.md`, `audit_report.md`, `LIQUID_GLASS_REDESIGN_PLAN.md`, `CHANGELOG.md`, `CONTRIBUTING.md`, `INSTALLATION.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`).
- **Missing root `LICENSE`:** `pyproject.toml` declares `license = {text = "MIT"}`, but no `LICENSE` file exists.

---

## 2. Module Inventory & Responsibilities

All Python source modules live under `paws_ai/`. Earlier documentation referenced non-existent packages (`paws_ai/pet/`, `paws_ai/platform/`, `paws_ai/utils/logging.py`); those do not exist.

| Path | Size | Responsibility |
|---|---|---|
| `paws_ai/__init__.py`, `__main__.py` | 126 B | Package marker and `python -m paws_ai` entrypoint |
| `paws_ai/app.py` | 8.9 KB | Composition root: constructs settings, pet, intelligence, monitoring, tray, hotkeys, and lazy dashboard; wires Qt signals |
| `paws_ai/config.py` | 6.1 KB | `Settings.from_environment()` reading `PAWS_*` environment variables |
| `paws_ai/tray.py` | 6.3 KB | `PetTray` (`QSystemTrayIcon` + context menu, monitoring toggle, dashboard launcher, error notifications) |
| `paws_ai/hotkeys.py` | 1.3 KB | `GlobalHotkeys` (`pynput` listener for toggle/quit) |
| `paws_ai/pet_widget.py` | 14.3 KB | Frameless, translucent, always-on-top `PetWidget` hosting `PetModelView` |
| `paws_ai/behavior.py` | 19.3 KB | `BehaviorController` state machine (movement, idle/sleep, reactions) |
| `paws_ai/pet_events.py` | 503 B | `PetEvent` enum dispatched from intelligence to pet |
| `paws_ai/pet_preferences.py`, `pet_preferences_store.py` | 5.8 KB | `PetPreferences` dataclass + `QSettings("PAWS AI", "PAWS AI")` persistence |
| `paws_ai/retention_settings.py` | 3.1 KB | Retention overrides stored in QSettings |
| `paws_ai/settings_dialog.py` | 4.1 KB | Pet settings dialog |
| `paws_ai/rendering/renderer.py` | 9.3 KB | `PetModelView` (`QWebEngineView` + loopback `ThreadingHTTPServer` serving Three.js bundle & `cat.glb`) |
| `paws_ai/rendering/web/` | 1.5 MB | `index.html`, `scene.js`, `animation_controller.js`, `camera_framing.js`, bundled `scene.bundle.js` (esbuild + Three.js) |
| `paws_ai/monitoring/service.py` | 16.1 KB | `ActivityMonitoringController` (daemon thread `PawsActivityMonitor`, lifecycle, retention loop, Qt signals) |
| `paws_ai/monitoring/pipeline.py` | 9.3 KB | `ActivityPipeline.poll()`: idle → foreground → exclusion → capture → change → OCR → observation |
| `paws_ai/monitoring/windows.py` | 2.2 KB | `WindowsForegroundWindowProvider` (Win32 foreground hwnd, title, process, bounds) |
| `paws_ai/monitoring/idle.py` | 1.9 KB | `WindowsIdleDetector` (`GetLastInputInfo` + `GetTickCount`) |
| `paws_ai/monitoring/capture.py` | 4.0 KB | `MSSScreenCapture` (foreground window bounds, RAM-only BGRA frames) |
| `paws_ai/monitoring/vision.py` | 2.7 KB | `OpenCVScreenChangeDetector` (downscaled grayscale diff + blake2b fingerprint) |
| `paws_ai/monitoring/ocr.py` | 4.9 KB | `PaddleOCRRecognizer` (lazy CPU PaddleOCR 3.x) + `OCRProcessor` (sensitive keyword/credential regex suppression) |
| `paws_ai/monitoring/exclusions.py` | 1.8 KB | `ExclusionPolicy` (lock screen, excluded processes, sensitive title substrings) |
| `paws_ai/monitoring/scheduler.py` | 1.9 KB | `CaptureScheduler` (5 s base, exponential backoff to 60 s, 60 s idle) |
| `paws_ai/monitoring/database.py` | 22.7 KB | `ActivityStore` (SQLite WAL, schema v2, per-call connection with `timeout=10.0`), `build_daily_summary` |
| `paws_ai/monitoring/retention.py` | 5.3 KB | `RetentionManager` (24 h detail / 40 d summary retention, retry/recovery) |
| `paws_ai/monitoring/diagnostics.py` | 1.7 KB | Structured `monitor stage=...` logger helper |
| `paws_ai/monitoring/models.py` | 1.7 KB | `WindowContext`, `CapturedFrame`, `OCRResult`, `ActivityObservation` |
| `paws_ai/intelligence/service.py` | 21.4 KB | `ActivityIntelligenceController` (bounded queue of 32, cache, rule-first + optional Ollama, analyzer, signals) |
| `paws_ai/intelligence/classifier.py` | 16.3 KB | `ActivityClassifier` (keyword/app rule tables + prompt builder + strict JSON response validator) |
| `paws_ai/intelligence/provider.py` | 11.0 KB | `LocalAIProvider` (`http.client` hardcoded to `127.0.0.1:11434`) + `available_system_memory_bytes()` |
| `paws_ai/intelligence/analyzer.py` | 11.2 KB | `ProductivityAnalyzer` (focus/distraction tracking → `ProductivityInsights` & `PetEvent`) |
| `paws_ai/intelligence/summary.py` | 12.5 KB | `SummaryPrompt`, `validate_recommendations`, `build_summary_with_optional_ai`, `build_local_summary` |
| `paws_ai/intelligence/settings.py`, `settings_store.py`, `settings_dialog.py` | 12.5 KB | `LocalAISettings` (default `qwen3:8b`, disabled), QSettings store, dialog |
| `paws_ai/intelligence/models.py` | 2.2 KB | `ActivityCategory`, `ClassificationSource`, `ProductivitySignal`, `ActivityClassification` |
| `paws_ai/analytics/engine.py` | 20.7 KB | `AnalyticsEngine`, `WorkSession`, `ContextSwitch`, `IdlePeriod`, `DailyAnalytics`, `RollingHistory` |
| `paws_ai/dashboard/window.py` | **103.9 KB** | `DashboardWindow` (2,644 lines, 6 pages) + inline "Liquid Glass" widgets |
| `paws_ai/dashboard/components.py` | 19.4 KB | Separate component set (`PremiumCard`, `StatusIndicator`, `MetricCard`, `EmptyState`, `SectionHeader`, `ConnectionStatus`, `ActivityTimeline`, `InsightPanel`) |
| `paws_ai/dashboard/charts.py` | 10.4 KB | QPainter charts (`CategoryBarChart`, `DailyUsageChart`, `Sparkline`) |
| `paws_ai/dashboard/data.py` | 6.4 KB | `DashboardData`, `DashboardSnapshot`, `DaySnapshot` |
| `paws_ai/dashboard/workers.py` | 13.8 KB | `DashboardWorkerManager` + 6 `QRunnable` workers (only `SnapshotWorker` actively drives UI) |

---

## 3. Dependencies & Runtime Environment

**Runtime (`.venv`, Python 3.12.10):**

| Package | Spec | Installed | Notes |
|---|---|---|---|
| `PySide6` (+ WebEngine) | `>=6.7,<7` | `6.12.1` | Core GUI + WebGL 3D pet |
| `pynput` | `>=1.7.7,<2` | `1.8.2` | Global hotkeys |
| `mss` | `>=10,<11` | `10.2.0` | Optional monitoring |
| `opencv-contrib-python` | `==4.10.0.84` | `4.10.0.84` | Pinned; change detection & BGRA→RGB |
| `numpy` | `==1.26.4` | `1.26.4` | Pinned for OpenCV/Paddle compatibility |
| `paddlepaddle` | `>=3.0,<4` | `3.3.1` | CPU OCR backend (in-process GIL risk) |
| `paddleocr` / `paddlex` | `>=3.0,<4` | `3.8.0` | Cached models: `PP-OCRv6_medium_det`, `PP-OCRv6_medium_rec` |
| `pywin32` | `>=306,<313` | `312` | Windows-only Win32 API |
| `pytest` / `pytest-qt` | `>=9,<10` / `>=4,<5` | `9.2.0` / `4.5.0` | Dev/test |
| `ruff` / `mypy` | `>=0.5,<1` / `>=1.10,<2` | `0.17.8` / `2.5.0` | Lint/type check |
| `requests` | (transitive) | `2.34.2` | Not used directly by `LocalAIProvider` |

**Dependency / packaging notes:**
- No embedding, vector DB, or cloud AI SDKs installed (`torch`, `sentence-transformers`, `chromadb`, `faiss`, `openai`, `anthropic` absent).
- Node `paws_ai/rendering/node_modules/` contains `three` and `esbuild` for bundling `scene.bundle.js`.
- `pyproject.toml` uses deprecated top-level `select` / `ignore` keys under `[tool.ruff]` instead of `[tool.ruff.lint]`.

---

## 4. Configuration, Schema & Live Database Audit

### Environment variables (`paws_ai/config.py` / `.env.example`)
Parsed: `PAWS_HOTKEY_TOGGLE`, `PAWS_HOTKEY_QUIT`, `PAWS_MOVEMENT_SPEED`, `PAWS_MOVEMENT_INTERVAL_MS`, `PAWS_MONITORING_ENABLED`, `PAWS_CAPTURE_INTERVAL_SECONDS`, `PAWS_MAX_CAPTURE_INTERVAL_SECONDS`, `PAWS_IDLE_THRESHOLD_SECONDS`, `PAWS_IDLE_INTERVAL_SECONDS`, `PAWS_DETAIL_RETENTION_HOURS`, `PAWS_SUMMARY_RETENTION_DAYS`, `PAWS_ACTIVITY_DATABASE`, `PAWS_DATA_DIR`, `PAWS_EXCLUDED_PROCESSES`, `PAWS_SENSITIVE_TITLE_TERMS`, `PAWS_LOCAL_AI_ENABLED`, `PAWS_ACTIVITY_INSIGHTS_ENABLED`.

**Config mismatch:** `PAWS_LOCAL_AI_ENABLED` and `PAWS_ACTIVITY_INSIGHTS_ENABLED` are parsed in `config.py` and documented in `.env.example`, but `app.py` never passes them to `ActivityIntelligenceController` or `LocalAISettingsStore` (which reads only QSettings `HKCU\Software\PAWS AI\PAWS AI`).

### SQLite schema v2 (`%LOCALAPPDATA%\PAWS AI\activity.sqlite3`)
- Mode: WAL, `PRAGMA user_version = 2`, new connection opened per method (`timeout=10.0`).
- Tables:
  - `activity_observations` (24 h retention; includes `ocr_text`, `ocr_confidence`, `activity_category`, `confidence`, `duration_seconds`, `is_idle`, `screen_changed`, `ocr_suppressed_sensitive`).
  - `daily_summaries` (40 d retention; JSON `payload_json` without persisted productivity/session totals).
  - `summary_jobs` (state machine: `pending` / `running` / `completed` / `failed` with `attempts` and `retry_after_utc`).

### Live database aggregate stats (2026-12-20; zero OCR text or titles inspected)
- File size: 90,112 bytes (+ `-wal` 0 B, `-shm` 32,768 B).
- `activity_observations`: **38 rows** (`2026-12-17T16:31Z` to `2026-12-18T07:47Z`; 2 on 2026-12-17 totaling 73 s, 36 on 2026-12-18 totaling 2,585 s).
- Categories: `coding` (13), `data_science` (2), `unknown` (23).
- OCR: **26 rows non-null** (avg confidence `0.908`), **0 suppressed**, 26 `screen_changed=1`, 9 `is_idle=1`.
- `daily_summaries`: **2 rows** — `2026-12-10` (13 obs, 6,411 s active, `local_aggregate_v1`, `ai_summary_status='disabled'`), `2026-12-17` (11 obs, 495 s active, `local_aggregate_v1`, `ai_summary_status='generated'`).
- `summary_jobs`: both `2026-12-10` and `2026-12-17` marked `completed` (1 attempt, no error).

---

## 5. Assets & License Audit

| Asset | Status |
|---|---|
| `assets/pet/cat.glb` (958 KB) | Production pet; CC0 1.0 cleared per `assets/pet/LICENSE.txt` |
| `assets/monkey/monkey_idle.png` (862 B) | No license provenance (do not ship) |
| `assets/pet_candidates/vuena-free-sample/` | CC0 1.0 sample archive (unused candidate) |
| `assets/pet_candidates/gobkit-vol8/` | CC0 1.0 (unused candidate) |
| `assets/pet_candidates/gobkit-vol6/` | Unverified (unused candidate) |
| `assets/pet_candidates/*.zip` | Unverified archives (do not extract/ship without review) |
| `assets/pet_candidates/production-backup/` | Backup preserved untouched |
| `paws_ai/rendering/web/scene.bundle.js` | Bundles Three.js (MIT) — ensure notice ships |

---

## 6. Findings on the Six Known Problems

1. **Freezes when Enable Monitoring is clicked:** Confirmed primary root cause is **in-process PaddleOCR GIL starvation** on the `PawsActivityMonitor` thread (live probe measured up to **22,593 ms** single main-thread stall on a 1600×900 frame, 10 stalls >250 ms across 2 frames). Secondary causes: synchronous GUI-thread SQLite/analytics reads in `DashboardWindow._refresh_activity`, per-call `sqlite3.connect(timeout=10.0)` contention, and `QMessageBox` confirmation overlapping cold Paddle init.
2. **Dashboard looks basic and unfinished:** `window.py` is a 2,644-line monolith combining inline "Liquid Glass" widgets with a second library in `components.py`, duplicating design tokens, monkey-patching `.set_value`/`.animate_entrance`, and leaving `workers.py` analytics/timeline workers mostly unused.
3. **Productivity results not displayed reliably:** Three compounding bugs:
   - Today's summary never exists (`WHERE local_date < today`), so Overview/Activity always show "No data yet".
   - `AnalyticsEngine.get_today_analytics()` / `get_analytics_for_date()` return `None` without a `daily_summaries` row; `app.py` omits `analytics_engine` from `build_summary_with_optional_ai()`, and `SummaryPrompt.build()` hits the same Catch-22 before commit.
   - `build_daily_summary()` does not store productivity/session metrics in `payload_json`, so values disappear once 24 h detail retention purges `activity_observations`.
   - Category mismatch: `ActivityCategory` emits `"administration"`, while `engine.py` checks `"administrative"` (plus 6 categories never emitted).
4. **Actual screenshot and OCR processing:** Verified working end-to-end both in live DB (26 non-null OCR rows, avg conf `0.908`) and live PaddleOCR 3.8.0 probe (conf `0.98–0.99`). However, sensitivity regex in `ocr.py` drops the entire frame's text on any single keyword hit (e.g., `"pin"`, `"otp"`, `"password"`), and real OCR/capture paths have zero unmocked automated tests.
5. **AI provider architecture:** Only `LocalAIProvider` (Ollama loopback `127.0.0.1:11434`) exists — no abstraction layer, cloud providers, or OpenLLM/NVIDIA code. Ollama `0.33.3` is live with 6 models, and both `chat_json("qwen3:8b")` (17.89 s cold) and `LiveOllamaSummaryTests` (34.66 s) passed. However, live classification is silently blocked on this host because **0.78 GiB free RAM** fails `_has_memory_headroom()` (`model.size_bytes + 1 GiB`). Also, strict enum validation rejects non-enum LLM outputs (e.g., `"code_editor"`).
6. **Embeddings and semantic memory:** Completely missing. Zero references to embeddings, vector stores, cosine similarity, or `/api/embeddings` exist in `paws_ai/`.

---

## 7. Test Suite, CI & Static Analysis Audit

- **Test file count:** 19 files (`tests/unit/` 7, `tests/integration/` 11, `tests/e2e/` 1), 232 `def test_*` functions.
- **Offline run (`pytest` inside sandbox):** `231 passed, 1 skipped` (17 subtests passed) in 72.00 s.
- **Live Ollama run (`tests/integration/test_ai_summary.py`):** `9 passed` in 34.66 s → **232/232 Python tests pass** with Ollama reachable.
- **CI gap:** `.github/workflows/ci.yml` filters `-m "not requires_ollama"`, but `LiveOllamaSummaryTests` does not carry `@pytest.mark.requires_ollama`.
- **Test blind spot:** `tests/integration/test_monitoring.py` mocks `paddleocr` and `mss`, so real OCR latency, memory use, and GIL blocking are completely untested.
- **JS renderer tests (`node --test paws_ai/rendering/test/*.test.js`):** `5/5 passed` in 293 ms.
- **Ruff (`ruff check .`):** **32 errors** (`20 E501`, `6 UP042`, `2 SIM102`, `1 SIM117`, `1 UP047`, `1 C401`, `1 B905`) + deprecated top-level keys in `pyproject.toml`.
- **MyPy (`mypy paws_ai`):** **80 errors across 15 files** (heavy concentration in `paws_ai/dashboard/window.py` from monkey-patched attributes and missing annotations).

---

## 8. Technical Debt & Risk Register

| Risk / Debt | Severity | Impact |
|---|---|---|
| In-process PaddleOCR GIL starvation | **Critical** | Freezes Qt GUI, pet, WebEngine, and dashboard for up to 22.6 s per frame |
| Broken today/historical analytics lifecycle | **Critical** | Dashboard displays "No data yet" today and erases historical productivity after 24 h |
| Unwired env vars + RAM headroom silently disabling Ollama | **High** | 60% of real observations remain `unknown` without visible user explanation |
| Synchronous DB queries on GUI thread + per-call SQLite connections | **High** | Secondary UI freezes up to 10 s under write contention |
| Monolithic `window.py` + dual component systems + 80 MyPy errors | **Medium** | Blocks reliable UI polish and causes runtime/maintenance fragility |
| Uncommitted repository reorganization + missing root `LICENSE` | **Medium** | Risk of losing work or unclear distribution rights |
| Missing OCR/capture unmocked smoke tests + missing `requires_ollama` marker | **Medium** | Regressions in real monitoring/AI paths escape CI |
| Overly broad OCR keyword suppression (`ocr.py`) | **Low–Medium** | Legitimate coding/docs screens containing words like `pin` or `password` lose all OCR context |
| Plaintext OCR text stored in SQLite (24 h) | **Low–Medium** | Acceptable for local-first if disclosed; future embeddings must enforce same retention/deletion rules |
| Missing `assets/monkey/monkey_idle.png` license | **Low (release blocker)** | Do not distribute unverified asset |
