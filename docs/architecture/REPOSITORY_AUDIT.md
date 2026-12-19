# Repository Audit — PAWS AI

**Date:** 2026-12-19  
**Scope:** `E:\projects\PAWS AI`  
**Status:** Discovery complete. No repository changes made yet.

---

## 1. Existing Architecture

PAWS AI is a local-first Windows desktop companion application written in Python 3.12+ using PySide6 for the UI layer. It is not currently a Git repository (no `.git` directory exists).

### Top-level responsibilities

| Layer | Modules | Responsibility |
|---|---|---|
| Application lifecycle | `paws_ai/app.py`, `paws_ai/__main__.py`, `paws_ai/__init__.py` | QApplication entry point, tray, hotkeys, window creation, signal wiring |
| Desktop pet | `pet_widget.py`, `pet_events.py`, `pet_preferences.py`, `pet_preferences_store.py`, `behavior.py`, `tray.py`, `settings_dialog.py`, `retention_settings.py` | Transparent 3D pet window, autonomous movement, cursor interaction, preferences |
| 3D rendering | `rendering/renderer.py`, `rendering/web/` | Qt WebEngine host for a bundled Three.js scene; GLB model playback |
| Monitoring / capture | `monitoring/pipeline.py`, `monitoring/service.py`, `monitoring/capture.py`, `monitoring/windows.py`, `monitoring/idle.py`, `monitoring/vision.py`, `monitoring/scheduler.py` | Foreground-window detection, idle detection, screen capture, screen-change detection, capture scheduling |
| OCR | `monitoring/ocr.py` | PaddleOCR CPU recognition with sensitive-content suppression |
| AI / intelligence | `intelligence/service.py`, `intelligence/classifier.py`, `intelligence/provider.py`, `intelligence/models.py`, `intelligence/settings.py`, `intelligence/settings_dialog.py`, `intelligence/settings_store.py`, `intelligence/summary.py`, `intelligence/analyzer.py` | Rule-first + optional Ollama local-model classification, bounded background worker, productivity analyzer |
| Storage | `monitoring/database.py`, `monitoring/retention.py` | SQLite activity observations, daily summaries, 24-hour detail / 40-day summary retention |
| Dashboard | `dashboard/window.py`, `dashboard/data.py`, `dashboard/components.py`, `dashboard/charts.py` | Liquid Glass analytics dashboard, six sections |
| Diagnostics | `monitoring/diagnostics.py` | Structured pipeline stage logging |
| Config | `paws_ai/config.py` | Frozen `Settings` dataclass loaded from environment variables |

### Key architectural characteristics

- **Local-first:** No cloud AI SDKs are declared. Ollama is reached only over `127.0.0.1:11434` via `http.client`.
- **Off by default:** Monitoring is disabled by default; requires explicit opt-in via tray or `PAWS_MONITORING_ENABLED=1`. A visible system tray is required for monitoring to start.
- **Off-UI-thread workers:** Monitoring and intelligence both run on daemon threads; UI remains responsive.
- **Rule-first AI:** Rule-based classification runs first; Ollama is used only as a fallback when rules are uncertain and local AI is enabled.
- **SQLite persistence:** Observations expire after 24 hours; daily aggregate summaries are retained for 40 days. Deletion only happens after a daily summary is committed.
- **Privacy by design:** Pre-capture exclusions (password managers, lock screen, sensitive titles), OCR credential-pattern suppression, no screenshots stored, no OCR text in logs.

---

## 2. Current Directory Structure

```
E:\projects\PAWS AI\
├── README.md
├── PROJECT_STATUS.md
├── requirements.txt                  # Core: PySide6, pynput
├── requirements-monitoring.txt       # Optional: MSS, OpenCV, NumPy, pandas, PaddlePaddle, PaddleOCR, pywin32
├── .github/
│   └── workflows/
│       └── ci.yml                    # Windows CI: compileall, unittest discover
├── paws_ai/
│   ├── __init__.py
│   ├── __main__.py
│   ├── app.py                        # Application entry point, lifecycle wiring
│   ├── config.py                     # Settings from environment
│   ├── hotkeys.py                    # Global hotkeys (Ctrl+Alt+P/Q)
│   ├── tray.py                       # System tray icon and menu
│   ├── pet_widget.py                 # Transparent 3D pet window
│   ├── pet_events.py                 # Typed pet productivity events
│   ├── pet_preferences.py            # Pet preference dataclasses
│   ├── pet_preferences_store.py      # Qt settings persistence for pet
│   ├── settings_dialog.py            # Pet settings dialog
│   ├── retention_settings.py         # Retention settings
│   ├── behavior.py                   # Autonomous pet behavior controller
│   ├── rendering/
│   │   ├── renderer.py               # Qt WebEngine Three.js host
│   │   └── web/                      # Three.js bundle, animation controller, HTML
│   ├── monitoring/
│   │   ├── __init__.py
│   │   ├── models.py                 # WindowContext, CapturedFrame, OCRResult, ActivityObservation
│   │   ├── pipeline.py               # ActivityPipeline.poll() — capture → OCR → AI classification
│   │   ├── service.py                # ActivityMonitoringController — daemon thread, start/pause/shutdown
│   │   ├── capture.py                # MSSScreenCapture — foreground window capture
│   │   ├── windows.py                # WindowsForegroundWindowProvider — Win32 foreground metadata
│   │   ├── idle.py                   # WindowsIdleDetector — Win32 last-input tick
│   │   ├── vision.py                 # OpenCVScreenChangeDetector — grayscale diff
│   │   ├── ocr.py                    # PaddleOCRRecognizer, OCRProcessor with suppression
│   │   ├── exclusions.py             # ExclusionPolicy — sensitive processes/titles
│   │   ├── scheduler.py              # CaptureScheduler — adaptive intervals
│   │   ├── database.py               # ActivityStore — SQLite, retention, summary jobs
│   │   ├── retention.py              # RetentionManager, SummaryGenerator, MaintenanceReport
│   │   ├── diagnostics.py            # log_monitor_stage, run_monitor_stage
│   │   └── capture.py (duplicate reference above)
│   ├── intelligence/
│   │   ├── __init__.py
│   │   ├── service.py                # ActivityIntelligenceController — bounded queue worker
│   │   ├── classifier.py             # ActivityClassifier — 10 rule-based categories
│   │   ├── provider.py               # LocalAIProvider — Ollama loopback HTTP client
│   │   ├── models.py                 # ActivityCategory, ActivityClassification, etc.
│   │   ├── settings.py               # LocalAISettings
│   │   ├── settings_dialog.py        # LocalAISettingsDialog
│   │   ├── settings_store.py         # LocalAISettingsStore
│   │   ├── summary.py                # build_summary_with_optional_ai
│   │   └── analyzer.py               # ProductivityAnalyzer — in-memory signals
│   ├── dashboard/
│   │   ├── __init__.py
│   │   ├── window.py                 # DashboardWindow — 2551 lines, six sections
│   │   ├── data.py                   # DashboardData — DashboardSnapshot assembly
│   │   ├── components.py             # UI components incl. a Sparkline class
│   │   └── charts.py                 # CategoryBarChart, DailyUsageChart, Sparkline
│   └── analytics/
│       └── engine.py                 # AnalyticsEngine — deterministic calculations
├── tests/
│   ├── test_config.py
│   ├── test_hotkeys.py
│   ├── test_renderer.py
│   ├── test_pet_preferences.py
│   ├── test_behavior.py
│   ├── test_pet_widget.py
│   ├── test_monitoring.py
│   ├── test_monitoring_ui.py
│   ├── test_activity_store.py
│   ├── test_ai_summary.py
│   ├── test_retention_e2e.py
│   ├── test_dashboard_data.py
│   ├── test_dashboard_window.py
│   ├── test_memory_delete.py
│   ├── test_dashboard_phase1.py
│   ├── test_retention_settings.py
│   ├── test_intelligence.py
│   ├── test_analytics.py
│   ├── test_analytics_integration.py
├── assets/
│   ├── pet/
│   │   ├── cat.glb                   # Production Vuena cat model (CC0)
│   │   └── LICENSE.txt
│   ├── monkey/
│   │   ├── monkey.glb                # Unused, NO license provenance
│   │   └── monkey_idle.png           # Unused reference image, NO license provenance
│   └── pet_candidates/
│       ├── vuena-free-sample/        # CC0 candidate (not shipped)
│       ├── gobkit-vol8/              # CC0 candidate (not shipped)
│       ├── gobkit-vol6/              # Unverified candidate
│       ├── *.zip                     # 3 zip files, licenses not reviewed
│       ├── production-backup/        # Backup, do not ship
│       ├── comparison-report.md
│       └── evaluation.html/js
├── docs/
│   ├── phase4-architecture-audit.md
│   ├── TEST_REPORT.md
│   ├── FEATURE_STATUS.md
│   ├── BUG_TRACKER.md
│   └── ASSET_LICENSES.md
```

---

## 3. Dependency Relationships

### Runtime (requirements.txt)
- `PySide6>=6.7,<7` — Qt GUI framework (Windows, Linux, macOS)
- `pynput>=1.7.7,<2` — Global hotkey registration

### Optional monitoring (requirements-monitoring.txt)
- `mss>=10,<11` — Screen capture (cross-platform, used on Windows)
- `opencv-contrib-python==4.10.0.84` — Screen-change detection
- `numpy==1.26.4` — Array ops for OCR / change detection
- `pandas>=2,<3` — Declared but **not imported anywhere in the source** (dead dependency candidate)
- `paddlepaddle>=3.0,<4` — PaddleOCR inference backend (heavy, Windows-only wheel)
- `paddleocr>=3.0,<4` — Local OCR recognition
- `pywin32>=306,<313; sys_platform == "win32"` — Win32 API for idle detection and foreground window metadata

### Internal (paws_ai package)
- `app.py` imports from: config, monitoring.database, monitoring.diagnostics, monitoring.models, monitoring.pipeline, monitoring.retention, dashboard.data, dashboard.window, hotkeys, intelligence.service, intelligence.settings, intelligence.settings_dialog, intelligence.settings_store, intelligence.summary, monitoring.service, pet_widget, pet_preferences_store, retention_settings, settings_dialog, tray
- `monitoring/pipeline.py` imports from: monitoring models, exclusions, diagnostics, scheduler, intelligence.provider
- `monitoring/service.py` imports from: monitoring database, retention, pipeline (via factory), config
- `intelligence/service.py` imports from: intelligence analyzer, classifier, models, provider, settings, monitoring.database, monitoring.models
- `monitoring/ocr.py` imports: cv2, numpy, paddleocr (lazy), monitoring.models
- `monitoring/windows.py` imports: pywintypes, win32api, win32con, win32gui, win32process
- `monitoring/idle.py` imports: win32api (lazy)
- `dashboard/*` imports: dashboard.data, dashboard.window, monitoring.database, intelligence, etc.

### Key dependency concerns
1. **`pandas` is declared in `requirements-monitoring.txt` but never imported** in any source file. It should be removed unless a future feature requires it.
2. **PaddlePaddle is a very heavy dependency** (~100+ MB wheel) for local OCR. It is optional and gated behind monitoring opt-in, which is acceptable, but its size should be documented.
3. **No Ollama Python client** is used — `LocalAIProvider` uses `http.client` directly against `127.0.0.1:11434`. This is good: no extra inference SDK dependency.
4. **`pynput`** requires admin/elevated privileges on Windows for global hotkeys — documented limitation.

---

## 4. Duplicate Modules

### Duplicate `Sparkline` class
- `paws_ai/dashboard/charts.py` (lines ~247-302): `Sparkline` class
- `paws_ai/dashboard/components.py` (around line 702): second `Sparkline` class

These appear to be functionally identical custom-painted sparkline widgets. One should be removed and the other imported where needed.

### Duplicate path constants / retention values
- `monitoring/capture.py` defines `DETAIL_RETENTION = timedelta(hours=24)` and `SUMMARY_RETENTION = timedelta(days=40)`
- `monitoring/database.py` defines `_DETAIL_RETENTION` and `_SUMMARY_RETENTION` with the same values
- `monitoring/retention.py` imports `DETAIL_RETENTION` and `SUMMARY_RETENTION` from `capture.py` and uses them as defaults

This is a minor duplication: `capture.py` exports retention constants that belong in `database.py` or `retention.py`. Not critical but worth consolidating.

### Dead / unused files
- `assets/monkey/monkey.glb` — retired per README, no license
- `assets/monkey/monkey_idle.png` — unused reference image, no license
- `assets/pet_candidates/*` — candidate models, not needed for release
- `pandas` dependency — declared, never imported

---

## 5. Dead Code Candidates

| Candidate | Location | Notes |
|---|---|---|
| `pandas` | `requirements-monitoring.txt` | Declared, zero imports in source |
| `assets/monkey/monkey.glb` | `assets/monkey/` | Retired per README; no license provenance |
| `assets/monkey/monkey_idle.png` | `assets/monkey/` | Reference only; no license provenance |
| `assets/pet_candidates/*` | `assets/pet_candidates/` | Candidate models, zip files, evaluation artifacts; not needed for release |
| Duplicate `Sparkline` | `dashboard/components.py` | Same class exists in `dashboard/charts.py` |

No obvious dead Python modules — every file under `paws_ai/` is imported or used by `app.py` or tests.

---

## 6. Test Inventory

20 test modules, ~232 tests (verified passing with Ollama available):

| Test module | Coverage | Environment dependencies |
|---|---|---|
| `test_config.py` | Settings parsing/validation | Offline |
| `test_hotkeys.py` | Global hotkeys | Offline (may require pynput) |
| `test_renderer.py` | Three.js bundle / renderer | Node.js |
| `test_pet_preferences.py` | Pet preferences | Offline |
| `test_behavior.py` | Pet behavior controller | Offline |
| `test_pet_widget.py` | Pet widget | Offscreen Qt |
| `test_monitoring.py` | Monitoring pipeline | Mocked MSS/window; offline |
| `test_monitoring_ui.py` | Monitoring UI integration | Offscreen Qt |
| `test_activity_store.py` | SQLite store | Offline |
| `test_ai_summary.py` | AI summary | Offline / mocked Ollama |
| `test_retention_e2e.py` | Retention end-to-end | Offline |
| `test_dashboard_data.py` | Dashboard data | Offline |
| `test_dashboard_window.py` | Dashboard window | Offscreen Qt |
| `test_memory_delete.py` | Data deletion | Offline |
| `test_dashboard_phase1.py` | Dashboard phase 1 | Offline |
| `test_retention_settings.py` | Retention settings | Offline |
| `test_intelligence.py` | Intelligence service | Mocked Ollama |
| `test_analytics.py` | Analytics engine | Offline |
| `test_analytics_integration.py` | Analytics integration | Offline |

**Tests requiring external services:** Ollama-dependent tests are skipped when Ollama is unavailable (verified: 232 passed with Ollama running vs. 185 passed / 1 skipped without it).

**No performance or security test directory exists.** The `tests/` directory is flat — no `unit/`, `integration/`, `e2e/` substructure.

---

## 7. Configuration Inventory

### Source code configuration
- `paws_ai/config.py` — `Settings` dataclass (frozen), `from_environment()` factory. All env vars documented in README.md table.

### Environment variables
| Variable | Default | Scope |
|---|---|---|
| `PAWS_HOTKEY_TOGGLE` | `<ctrl>+<alt>+p` | Hotkeys |
| `PAWS_HOTKEY_QUIT` | `<ctrl>+<alt>+q` | Hotkeys |
| `PAWS_MOVEMENT_SPEED` | `85` | Pet movement |
| `PAWS_MOVEMENT_INTERVAL_MS` | `16` | Pet movement |
| `PAWS_MONITORING_ENABLED` | `0` | Monitoring opt-in |
| `PAWS_CAPTURE_INTERVAL_SECONDS` | `5` | Capture |
| `PAWS_MAX_CAPTURE_INTERVAL_SECONDS` | `60` | Capture |
| `PAWS_IDLE_THRESHOLD_SECONDS` | `120` | Idle |
| `PAWS_IDLE_INTERVAL_SECONDS` | `60` | Idle |
| `PAWS_DETAIL_RETENTION_HOURS` | `24` | Retention |
| `PAWS_SUMMARY_RETENTION_DAYS` | `40` | Retention |
| `PAWS_ACTIVITY_DATABASE` | `%LOCALAPPDATA%\PAWS AI\activity.sqlite3` | Storage |
| `PAWS_DATA_DIR` | `%LOCALAPPDATA%\PAWS AI` | Storage |
| `PAWS_EXCLUDED_PROCESSES` | built-in set | Privacy |
| `PAWS_SENSITIVE_TITLE_TERMS` | built-in set | Privacy |
| `PAWS_LOCAL_AI_ENABLED` | `0` | Local AI |
| `PAWS_ACTIVITY_INSIGHTS_ENABLED` | `0` | Insights |

### Missing
- No `.env.example` file exists
- No `pyproject.toml` exists (only `requirements.txt` and `requirements-monitoring.txt`)
- No `CONTRIBUTING.md`, `SECURITY.md`, `CHANGELOG.md`
- No `.github/` beyond `ci.yml`

---

## 8. Security Concerns

### Critical

1. **`monitoring/pipeline.py` lines 307-312: silent exception swallowing.** Two `except Exception: pass` blocks around Ollama `chat_json()` calls catch ALL exceptions including `LocalAIError` and generic `Exception` without logging or re-raising. This violates the project's own "do not silently swallow exceptions" security rule. Inference failures are silently dropped and rule-based classification continues — acceptable behavior, but the failure must at least be logged at WARNING level for observability.

2. **No `.env.example`** — developers may accidentally commit real credentials if they create a `.env` file.

3. **No `SECURITY.md`** — no security policy, no vulnerability reporting process.

4. **OCR text containing credentials is suppressed** (good), but window titles and application names are stored in SQLite unencrypted. A user with file access can read them.

5. **Global hotkeys via `pynput`** may require elevated privileges on Windows — potential UAC prompt or silent failure.

6. **No API keys in source** — verified clean. Ollama is loopback-only.

### Moderate

7. **`ActivityStore` stores window titles and application names** in SQLite plaintext. These may contain sensitive information (document names, URLs, etc.).

8. **Database WAL mode** — `PRAGMA journal_mode = WAL` creates `-wal` and `-shm` sidecar files that may linger after crashes.

---

## 9. Technical Debt

| Item | Location | Severity | Notes |
|---|---|---|---|
| Silent exception swallowing | `monitoring/pipeline.py:307-312` | High | Two bare `except Exception: pass` blocks; no logging of inference failures |
| Duplicate `Sparkline` class | `dashboard/charts.py` vs `dashboard/components.py` | Medium | Same widget defined twice; consolidation candidate |
| `pandas` unused dependency | `requirements-monitoring.txt` | Low | Declared, never imported |
| Retention constants duplicated | `monitoring/capture.py` vs `monitoring/database.py` | Low | `DETAIL_RETENTION`/`SUMMARY_RETENTION` in both |
| Flat test directory | `tests/` | Low | No unit/integration/e2e separation |
| No `.env.example` | Project root | Medium | Credential safety |
| No `pyproject.toml` | Project root | Medium | Only `requirements.txt` |
| No `SECURITY.md` / `CONTRIBUTING.md` / `CHANGELOG.md` | Project root | Medium | Missing standard docs |
| Not a Git repository | `.git` missing | High | No version control, no branching, no CI integration |
| `monitoring/service.py` initializes SQLite at launch even when monitoring disabled | `monitoring/service.py:_run` | Low | Creates database file at startup with monitoring off (BUG_TRACKER Q-001) |
| Sensitive title substring matching | `monitoring/exclusions.py` | Medium | "login", "vault" can exclude ordinary windows (usability issue) |
| `dashboard/window.py` is 2551 lines | `dashboard/window.py` | Medium | Large single file; hard to maintain |
| `dashboard/components.py` is 507 lines with duplicate Sparkline | `dashboard/components.py` | Medium | Contains duplicate Sparkline class |

---

## 10. Recommended Changes

### Immediate (before any restructuring)
1. **Fix silent exception swallowing** in `monitoring/pipeline.py:307-312` — replace `except Exception: pass` with targeted `except LocalAIError` logging at WARNING level.
2. **Git init** — the project is not under version control. Initialize a Git repository before making any changes.
3. **Create `.env.example`** with placeholder-only values.

### Phase 2 (Backup and change control)
4. **Create `PROJECT_STATUS.md`** as the single authoritative status document (the current one is dated 2026-12-19 but should be the source of truth going forward).
5. **Create a dedicated branch** for the standardization work.

### Phase 3 (Directory standardization)
6. **Consider src-based layout** — move `paws_ai/` to `src/paws_ai/` only if it can be done safely with import updates across all files and tests. Given the application's small size (~20 modules), a flat `paws_ai/` package is acceptable and simpler; a src-based layout is optional.
7. **Consolidate `Sparkline`** into one file (`dashboard/charts.py` is the natural home since it's a chart component).

### Phase 4 (Naming and coding standards)
8. **Add type hints** to public interfaces (already largely present).
9. **Add docstrings** to public APIs where missing.

### Phase 5 (Test suite audit)
10. **Reorganize tests** into `tests/unit/`, `tests/integration/`, `tests/e2e/` subdirectories.
11. **Separate Ollama-dependent tests** from offline tests; mark them clearly.
12. **Do not delete tests** merely to reduce count — only remove duplicates or obsolete tests with written justification.

### Phase 6 (Dependency cleanup)
13. **Remove `pandas`** from `requirements-monitoring.txt` (unused).
14. **Add `pyproject.toml`** as central configuration.
15. **Add `.env.example`** with placeholders only.

### Phase 7 (Architectural boundaries)
16. **Remove AI classification logic from `monitoring/pipeline.py`** — the pipeline hardcodes `model_name="qwen3:0.6b"` and duplicates provider logic outside the intelligence layer. Move AI classification entirely into `intelligence/` and have the pipeline emit observations only.
17. **Keep business logic out of dashboard widgets** — verified: dashboard reads from `DashboardData` and `AnalyticsEngine`, no direct database queries in UI components.

### Phase 8 (Logging and error handling)
18. **Log inference failures** in `pipeline.py` at WARNING level instead of silent `pass`.
19. **No sensitive OCR text in logs** — already satisfied; diagnostics log stage names and durations only.

### Phase 9 (CI)
20. **Expand `.github/workflows/ci.yml`** — add ruff linting, formatting check, type checking, offline unit tests, dependency vulnerability check. Do not require Ollama in CI.

### Phase 10 (Documentation)
21. **Write `README.md`** (exists, needs update post-migration), `CHANGELOG.md`, `CONTRIBUTING.md`, `SECURITY.md`.
22. **Write `docs/architecture/SYSTEM_ARCHITECTURE.md`**, `docs/development/DEVELOPMENT_SETUP.md`, `docs/development/TEST_STRATEGY.md`, `docs/privacy/PRIVACY_MODEL.md`.

### Phase 11 (Validation)
23. **Run full offline test suite** after every migration.
24. **Verify app startup and shutdown** after every migration.
25. **Verify no regressions** in dashboard navigation, database compatibility, provider connectivity.

---

## 11. Migration Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Import breakage from module moves | Medium | High | Update all imports incrementally; run import checks after each move |
| Test breakage from test reorganization | Medium | Medium | Keep test names intact; only move files, update imports |
| Data loss from database changes | Low | Critical | Do not modify `monitoring/database.py` schema; retention behavior unchanged |
| Silent exception fix changes error behavior | Low | Low | Add logging; behavior (rule-based fallback) unchanged |
| Git init on existing files | Low | Low | No history to lose; initialize fresh |

**Go/no-go:** Safe to proceed with Phase 2 (git init, backup/change control) and Phase 3 (incremental module moves with import updates). No data-destructive operations planned.

---

**Next step:** Present this audit to the user, then proceed with Phase 2 (git initialization, backup, branch creation) followed by incremental Phase 3/4 migrations.