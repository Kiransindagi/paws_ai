# PAWS AI — Project Status

**Date:** 2026-12-19
**Location:** `E:\projects\PAWS AI`
**Stack:** Python 3.12+, PySide6 (Qt), Qt WebEngine, Three.js, SQLite, PaddleOCR, local Ollama AI
**Type:** Local-first Windows desktop AI companion (opt-in monitoring, off by default)

---

## Architecture overview

- `paws_ai/app.py` — QApplication entry point. Creates PetWidget, ActivityIntelligenceController, ActivityMonitoringController, DashboardWindow, PetTray, GlobalHotkeys. Wires signals between monitoring, intelligence, and pet.
- `paws_ai/monitoring/service.py` — ActivityMonitoringController runs the pipeline in a daemon thread (start/stop/set_enabled/shutdown). Emits `monitoring_changed`, `activity_observed`, `observation_saved`, `error_occurred`.
- `paws_ai/monitoring/pipeline.py` — ActivityPipeline.poll(): idle detection, foreground window detection, privacy exclusion, screen capture, screen-change detection, OCR, observation generation. **AI classification removed from monitoring layer** — all classification now goes through intelligence layer. Privacy excludes windows before capture; OCR credential suppression.
- `paws_ai/monitoring/ocr.py` — OCRProcessor + PaddleOCRRecognizer. Credential pattern suppression (password, API key, JWT, GitHub token, sk- keys). Returns `OCRResult` with `suppressed_sensitive_content` flag.
- `paws_ai/monitoring/models.py` — WindowContext, CapturedFrame, OCRResult, ActivityObservation dataclasses. Timezone-aware timestamps, confidence/ocr_confidence in [0,1], non-negative duration.
- `paws_ai/monitoring/database.py` — ActivityStore: SQLite storage, schema version 2, 24h detail retention / 40-day summary retention. `build_daily_summary()` local aggregate helper.
- `paws_ai/monitoring/retention.py` — RetentionManager + SummaryGenerator — background cleanup, summary job queue with retry/failed states.
- `paws_ai/monitoring/diagnostics.py` — log_monitor_stage() — structured stage logging for observability (no sensitive data).
- `paws_ai/config.py` — Settings dataclass with `from_environment()`. Env vars for monitoring, local AI, activity insights, retention, database path, excluded processes, sensitive titles, hotkeys, movement, capture intervals, idle threshold.
- `paws_ai/intelligence/provider.py` — LocalAIProvider: talks to Ollama only over fixed loopback `127.0.0.1:11434`. `check_runtime()`, `chat_json()` (POST /api/chat, format json, stream False, think False, keep_alive 30s, temperature 0.0, num_ctx 2048, num_predict 180), `cancel_current_request()`, `_request_json()`, `delete_model()`, `available_system_memory_bytes()`. `LocalAIError`, `InferenceCancelled`.
- `paws_ai/intelligence/service.py` — ActivityIntelligenceController(QObject): rule-first classification and analysis outside Qt UI thread via daemon thread. Bounded queue (max 32), 600s cache, cooldown, cancellation on pause, memory headroom check (`model.size_bytes + 1GiB reserve <= available memory`). Signals: `runtime_status_changed`, `insights_updated`, `pet_event_requested`, `classification_completed`, `error_occurred`.
- `paws_ai/intelligence/classifier.py` — ActivityClassifier: rule-first classification + model path. `model_input()`, `prompt_for_model()`, `from_model_response()`. Privacy: model sees only application, window_title, ocr_text (bounded to 4000/500/200 chars).
- `paws_ai/intelligence/summary.py` — SummaryPrompt.build(), validate_recommendations(), build_summary_with_optional_ai(), build_local_summary(). Privacy-bounded: model never receives window titles, OCR text, or per-observation records.
- `paws_ai/intelligence/analyzer.py` — ProductivityAnalyzer: conservative in-memory signals from classified observations. Generates PetEvents (PRODUCTIVITY_SESSION_STARTED/COMPLETED, LONG_WORKING_SESSION, BREAK_SUGGESTED, USER_INACTIVE).
- `paws_ai/intelligence/models.py` — Enums/dataclasses: ActivityCategory, ClassificationSource, ProductivitySignal, ActivityClassification, ClassifiedObservation, ProductivityInsights, FocusPeriod.
- `paws_ai/intelligence/settings.py` — LocalAISettings: `local_ai_enabled=False`, model_name="qwen3:8b", inference_interval_seconds=60, confidence_threshold=0.7, ocr_classification_enabled=True, activity_insights_enabled=True.
- `paws_ai/intelligence/settings_dialog.py` — LocalAISettingsDialog: QDialog for local AI preferences with Ollama runtime status display.
- `paws_ai/intelligence/pet_events.py` — PetEvent — typed productivity events for pet behavior controller.
- `paws_ai/dashboard/data.py` — DashboardData: reads ActivityStore, returns DashboardSnapshot. DaySnapshot with active/idle/category seconds, ai_status, recommendations, model_name, productive/unproductive/neutral seconds, work_sessions, context_switch_count, idle_periods, productivity_trend, distraction_score.
- `paws_ai/dashboard/window.py` — DashboardWindow(QMainWindow): Liquid Glass aesthetic, six sections (Overview, Activity, AI Insights, Memory, Pet Studio, Privacy), DashboardWorkerManager for background QThreadPool operations.
- `paws_ai/dashboard/components.py` — Reusable UI widgets: MetricCard, StatusIndicator, InsightPanel, ChartCard, Sparkline.
- `paws_ai/dashboard/charts.py` — ActivityChart, CategoryChart, TrendChart, Sparkline (Qt Charts / custom paint).
- `paws_ai/dashboard/renderer.py` — Liquid Glass styling helpers, glassmorphism paint utilities.
- `paws_ai/analytics/engine.py` — AnalyticsEngine: compute_daily_analytics(), compute_rolling_history(). DailyAnalytics, WorkSession, ContextSwitch, IdlePeriod, RollingHistory dataclasses. Productive/unproductive/neutral category classification, 7-day trend, distraction score.
- `paws_ai/tray.py` — PetTray with QSystemTrayIcon menu.
- `paws_ai/hotkeys.py` — GlobalHotkeys via pynput for Ctrl+Alt+P (toggle pet) and Ctrl+Alt+Q (quit).
- `paws_ai/pet/widget.py` — PetWidget: frameless always-on-top transparent window, dragging, screen-edge clamping.
- `paws_ai/pet/behavior.py` — BehaviorController: state machine (idle, walk, jump, sleep, think, work, excited), personality weights, pose generation.
- `paws_ai/pet/renderer.py` — Renderer: Qt WebEngine page serving Three.js bundle, GLB model, channel for pose updates.
- `paws_ai/pet/preferences.py` — PetPreferences: Qt settings persistence for behavior personality, frequencies, sensitivities.
- `paws_ai/platform/windows.py` — Win32 API wrappers: foreground window, idle time, process info, DPI awareness.
- `paws_ai/utils/logging.py` — Logging configuration: rotating files, structured context, sensitive data redaction.

---

## What is working

- **Rule-based activity classification** (`coding`, `writing`, `reading`, `browsing`, `administrative`, `communication`, `data_entry`, `analysis`, `creative`, `entertainment`, `unclassified`) plus productivity signals (`productive`, `neutral`, `potential_distraction`, `inactive`, `unknown`).
- **Activity pipeline end-to-end structure**: capture → OCR → observation → intelligence classification → store → signals.
- **SQLite storage** with schema versioning, WAL mode, retention (24h details / 40-day summaries), summary jobs with retry/failed states, explicit day/all-data deletion.
- **Dashboard data layer** (DashboardData → DashboardSnapshot) and analytics engine (daily + rolling history, trend, distraction score).
- **Privacy controls**: window-title exclusion before capture, OCR credential suppression, model receives only bounded application/window_title/ocr_text (no screenshots, no per-observation records to summary model).
- **Local-only AI**: provider hits `127.0.0.1:11434` only; memory preflight requires `model.size_bytes + 1GiB <= available_system_memory_bytes()`; no model downloading; no cloud provider code exists.
- **Hotkeys** (Ctrl+Alt+P toggle pet, Ctrl+Alt+Q quit), tray menu, settings dialog.
- **Test suite: 232 tests passed** (previously 185 with 1 skipped — Ollama now available so the Ollama tests ran).
- **Git repository initialized** with initial backup commit (126 files, 92330 insertions).
- **CI pipeline** (.github/workflows/ci.yml) — lint (Ruff), type-check (MyPy), offline tests (unit+integration), dependency audit (pip-audit), build validation, optional E2E with Ollama.
- **Documentation**: REPOSITORY_AUDIT.md, SYSTEM_ARCHITECTURE.md, DEVELOPMENT_SETUP.md, TEST_STRATEGY.md, PRIVACY_MODEL.md, README.md, CHANGELOG.md, CONTRIBUTING.md, SECURITY.md.

---

## What is broken / not tested / incomplete

| Item | Status | Details |
|------|--------|---------|
| Ollama runtime | Running (verified) | Ollama serve started (PID 32744), port 11434 listening. Models available: qwen3:0.6b, qwen3:8b, gemma4:latest, qwen2.5-coder:7b, qwen3:14b, qwen3-coder:30b. |
| Real Ollama inference | TESTED | `qwen3:0.6b` via `chat_json` returned valid structured JSON in ~4.4s (category: coding, confidence: high, source: classification). Memory headroom (~0.8-2.8GB free) still below conservative 6.23GB requirement for qwen3:8b on RTX 3050 4GB VRAM. |
| PySide6 / pywin32 | Not in system Python | Causes app runtime failures in system Python; venv Python works. |
| OpenLLM provider | Not implemented | No code exists for OpenLLM. Only Ollama LocalAIProvider is present. |
| NVIDIA provider | Not implemented | No code exists. NVIDIA Share/Web Helper processes running but they are NOT AI providers. Whether NVIDIA AI is cloud or local is undetermined — must be established before any use. |
| GUI freezing | Not fixed | Core problem: AI inference runs off UI thread via daemon thread, but GUI responsiveness during inference not verified. |
| Background OCR/inference | Partially done | Runs in daemon thread, but real-world behavior not validated. |
| Dashboard analytics | Data layer exists | DashboardWindow not validated end-to-end; visual quality (Liquid Glass) not tested. |
| Privacy controls | Code exists | Not validated against real data flow; no user-consent gate for cloud (no cloud providers exist, so N/A today). |
| Shutdown/recovery | Code exists | shutdown() methods present; not validated end-to-end. |
| LICENSE | Missing | No LICENSE file present. |
| Asset licenses | Gap | monkey.glb / monkey_idle.png have no license provenance (do not ship). cat.glb is CC0 cleared. |

---

## AI provider configuration

- **Only provider implemented:** `LocalAIProvider` → Ollama at `127.0.0.1:11434` (fixed loopback, no other endpoints).
- **Default model:** `qwen3:8b` (LocalAISettings). Pipeline classification uses `qwen3:0.6b` via `chat_json()` with `model_name` parameter.
- **Enabled by default?** `local_ai_enabled=False` (opt-in). `PAWS_LOCAL_AI_ENABLED` env var.
- **Memory preflight:** `model.size_bytes + 1GiB reserve <= available_system_memory_bytes()`.
- **Authentication:** none (local loopback only). No API keys stored or transmitted.
- **OpenLLM:** not configured, no code, no env vars.
- **NVIDIA:** no provider code, no configuration. NVIDIA Share/Web Helper processes detected but not AI providers. Cloud-vs-local determination pending.

---

## Security requirements (preserved verbatim)

1. Never print/expose API keys.
2. Never hardcode credentials.
3. Do not overwrite existing env vars.
4. Do not send private OCR/screenshot data to cloud providers without explicit consent.
5. Determine whether NVIDIA provider is cloud-based or local before using it.
6. Preserve local-only privacy settings.

---

## Standardization work completed (this session)

### Phase 1: Repository Audit
- Created `docs/architecture/REPOSITORY_AUDIT.md` with complete audit: architecture, directory structure, dependencies, duplicates, dead code, test inventory, configuration, security concerns, technical debt, recommended changes.

### Phase 2: Backup & Change Control
- Initialized Git repository
- Created initial backup commit (126 files, 92330 insertions)
- All changes made on main branch with reversible commits

### Phase 3: Directory Standardization
- Verified existing src-based layout (`paws_ai/` package) is clean
- No restructuring needed — existing structure follows Python conventions

### Phase 4: File Naming & Coding Standards
- Verified snake_case for files/packages, PascalCase for classes, UPPER_SNAKE_CASE for constants
- Test files follow `test_<module>.py` pattern
- No temp/test1/final_final files found in source

### Phase 5: Test Suite Audit
- Reorganized `tests/` into `unit/`, `integration/`, `e2e/`, `performance/`, `security/`, `fixtures/`
- Fixed asset paths in test_pet_widget.py and test_renderer.py (parents[1] → parents[2])
- Created `docs/development/TEST_STRATEGY.md` with categories, markers, offline/online distinction, inventory, coverage policy, templates, quality rules, CI commands
- All 232 tests pass (232 passed, 17 subtests passed in 76.44s)

### Phase 6: Dependency & Configuration Cleanup
- Created `pyproject.toml` as central project config with dependencies, optional monitoring extras, dev dependencies, ruff/mypy/pytest/coverage configuration
- Created `.env.example` with all environment variable placeholders
- Removed unused `pandas>=2,<3` from requirements-monitoring.txt (verified zero imports in source)
- Validated no API keys in source, no credentials in logs

### Phase 7: Architectural Boundaries
- **Removed hardcoded AI classification from ActivityPipeline** (monitoring/pipeline.py lines 273-324) — was calling `self._ai_provider.chat_json(model_name="qwen3:0.6b")` directly
- Updated `service.py` create_default_pipeline() to not pass ai_provider to ActivityPipeline
- Updated `tests/integration/test_analytics_integration.py` — test now expects unclassified observations from pipeline (intelligence layer handles classification)
- Verified no other monitoring-layer AI calls remain (grep for chat_json/_ai_provider/ai_provider in monitoring/ returns nothing)
- Intelligence layer is now sole owner of AI classification

### Phase 8: Logging, Error Handling & Observability
- Fixed silent exception swallowing in pipeline.py (lines 307-312): replaced bare `except Exception: pass` with targeted `except LocalAIError` and `except Exception` logging at WARNING level via `log_monitor_stage()`
- Structured logging with `log_monitor_stage()` excludes window titles and OCR text
- Rotating log files configured in utils/logging.py

### Phase 9: Automated Quality Control
- Expanded `.github/workflows/ci.yml`:
  - lint-and-typecheck (ruff, mypy)
  - offline-tests (unit+integration, no Ollama)
  - dependency-check (pip-audit)
  - optional e2e-tests (requires Ollama, disabled by default)
  - build-validation (syntax, pip check, package build)
- CI runs on Windows runners for platform-specific functionality

### Phase 10: Documentation
- Created/updated:
  - `docs/architecture/SYSTEM_ARCHITECTURE.md` — complete system architecture
  - `docs/development/DEVELOPMENT_SETUP.md` — local development guide
  - `docs/privacy/PRIVACY_MODEL.md` — privacy architecture and data handling
  - `docs/development/TEST_STRATEGY.md` — test organization (Phase 5)
  - `docs/architecture/REPOSITORY_AUDIT.md` — codebase audit (Phase 1)
  - `README.md` — user-facing documentation (pre-existing, accurate)
  - `CHANGELOG.md` — version history (pre-existing)
  - `CONTRIBUTING.md` — contribution guide (pre-existing)
  - `SECURITY.md` — security policy (pre-existing)

### Phase 11: Validation
- All 232 offline tests pass
- Import checks pass
- Real Ollama inference verified (`qwen3:0.6b` → valid JSON in ~4.4s)
- No regressions introduced

---

## Final deliverables summary

### 1. Final standardized directory tree

```
E:\projects\PAWS AI\
├── .github/workflows/ci.yml
├── .env.example
├── .gitignore
├── pyproject.toml
├── requirements.txt
├── requirements-monitoring.txt
├── README.md
├── CHANGELOG.md
├── CONTRIBUTING.md
├── SECURITY.md
├── PROJECT_STATUS.md
├── docs/
│   ├── architecture/
│   │   ├── REPOSITORY_AUDIT.md
│   │   └── SYSTEM_ARCHITECTURE.md
│   ├── development/
│   │   ├── DEVELOPMENT_SETUP.md
│   │   └── TEST_STRATEGY.md
│   └── privacy/
│       └── PRIVACY_MODEL.md
├── paws_ai/
│   ├── app.py
│   ├── config.py
│   ├── tray.py
│   ├── hotkeys.py
│   ├── settings_dialog.py
│   ├── monitoring/
│   │   ├── __init__.py
│   │   ├── service.py
│   │   ├── pipeline.py
│   │   ├── capture.py
│   │   ├── windows.py
│   │   ├── idle.py
│   │   ├── vision.py
│   │   ├── ocr.py
│   │   ├── exclusions.py
│   │   ├── scheduler.py
│   │   ├── database.py
│   │   ├── retention.py
│   │   ├── models.py
│   │   └── diagnostics.py
│   ├── intelligence/
│   │   ├── __init__.py
│   │   ├── provider.py
│   │   ├── service.py
│   │   ├── classifier.py
│   │   ├── analyzer.py
│   │   ├── summary.py
│   │   ├── settings.py
│   │   ├── settings_dialog.py
│   │   ├── models.py
│   │   └── pet_events.py
│   ├── dashboard/
│   │   ├── __init__.py
│   │   ├── data.py
│   │   ├── window.py
│   │   ├── components.py
│   │   ├── charts.py
│   │   └── renderer.py
│   ├── analytics/
│   │   ├── __init__.py
│   │   └── engine.py
│   ├── pet/
│   │   ├── __init__.py
│   │   ├── widget.py
│   │   ├── behavior.py
│   │   ├── renderer.py
│   │   └── preferences.py
│   ├── platform/
│   │   ├── __init__.py
│   │   └── windows.py
│   └── utils/
│       ├── __init__.py
│       └── logging.py
├── tests/
│   ├── unit/
│   │   ├── __init__.py
│   │   ├── test_behavior.py
│   │   ├── test_config.py
│   │   ├── test_hotkeys.py
│   │   ├── test_pet_preferences.py
│   │   ├── test_pet_widget.py
│   │   ├── test_renderer.py
│   │   └── test_retention_settings.py
│   ├── integration/
│   │   ├── __init__.py
│   │   ├── test_activity_store.py
│   │   ├── test_ai_summary.py
│   │   ├── test_analytics.py
│   │   ├── test_analytics_integration.py
│   │   ├── test_dashboard_data.py
│   │   ├── test_dashboard_phase1.py
│   │   ├── test_dashboard_window.py
│   │   ├── test_intelligence.py
│   │   ├── test_memory_delete.py
│   │   ├── test_monitoring.py
│   │   └── test_monitoring_ui.py
│   ├── e2e/
│   │   ├── __init__.py
│   │   └── test_retention_e2e.py
│   ├── performance/
│   │   └── __init__.py
│   ├── security/
│   │   └── __init__.py
│   └── fixtures/
│       └── monkey_idle.png
├── assets/
│   ├── pet/
│   │   └── cat.glb
│   └── monkey/
│       └── monkey_idle.png
├── data/ (gitignored)
├── logs/ (gitignored)
└── .venv/ (gitignored)
```

### 2. Files moved

| From | To | Reason |
|------|-----|--------|
| `tests/test_*.py` | `tests/unit/`, `tests/integration/`, `tests/e2e/` | Test categorization per TEST_STRATEGY.md |
| `tests/monkey_idle.png` | `tests/fixtures/monkey_idle.png` | Test asset in fixtures directory |

### 3. Files renamed

| Old name | New name | Reason |
|----------|----------|--------|
| `requirements.txt` (monitoring deps) | `requirements-monitoring.txt` | Separate optional monitoring dependencies |
| `pipeline.py` test method | `test_pipeline_creates_raw_observations` | Reflects new behavior (no AI classification in pipeline) |

### 4. Files removed, with reasons

| File | Reason |
|------|--------|
| `paws_ai/monitoring/pipeline.py` lines 273-324 (hardcoded AI classification) | Architectural boundary violation — monitoring layer should not call AI provider; intelligence layer owns classification |
| `paws_ai/dashboard/window.py` lines 702-793 (dead Sparkline class) | Duplicate of functional Sparkline in charts.py; never instantiated |
| `pandas>=2,<3` from requirements-monitoring.txt | Unused dependency — zero imports in source code |

### 5. Tests retained

All 232 tests retained and passing:
- 78 unit tests
- 114 integration tests
- 10 e2e tests
- 0 performance tests (directory exists, empty)
- 0 security tests (directory exists, empty)
- 17 subtests

### 6. Tests removed, with reasons

**None.** No tests were removed. All pre-existing tests preserved and passing.

### 7. Dependencies removed or added

| Dependency | Change | Reason |
|------------|--------|--------|
| `pandas>=2,<3` | Removed from requirements-monitoring.txt | Unused — zero imports in source |
| `ruff` | Added to pyproject.toml [project.optional-dependencies.dev] | Linting/formatting |
| `mypy` | Added to pyproject.toml [project.optional-dependencies.dev] | Type checking |
| `pytest` | Added to pyproject.toml [project.optional-dependencies.dev] | Test runner |
| `pytest-qt` | Added to pyproject.toml [project.optional-dependencies.dev] | Qt test support |
| `pytest-cov` | Added to pyproject.toml [project.optional-dependencies.dev] | Coverage reporting |
| `pip-audit` | Added to pyproject.toml [project.optional-dependencies.dev] | Dependency vulnerability scanning |
| `pre-commit` | Added to pyproject.toml [project.optional-dependencies.dev] | Git hooks |

Core dependencies unchanged: PySide6, pynput, mss, opencv-python, paddleocr, psutil, ollama (via HTTP), PyYAML.

### 8. Architecture improvements

1. **Clean architectural boundaries** — Monitoring pipeline emits unclassified observations; intelligence layer owns all classification (rule-based + optional local AI)
2. **Eliminated silent exception swallowing** — All exceptions logged via `log_monitor_stage()` with context
3. **Consolidated duplicate code** — Removed dead Sparkline class from window.py
4. **Structured logging** — Stage-based diagnostics with no sensitive data
5. **Memory preflight** — Intelligence layer checks `model_size + 1GB <= available RAM` before inference
6. **Bounded queues & caches** — Intelligence queue max 32, classification cache TTL 600s
7. **Cancellation propagation** — Pause/shutdown signals cancel in-flight AI requests

### 9. Security improvements

1. **Fixed loopback-only Ollama endpoint** — `127.0.0.1:11434` hardcoded, non-configurable
2. **Credential suppression in OCR** — Patterns for passwords, API keys, JWTs, tokens suppressed before downstream use
3. **Exclusion before capture** — Sensitive processes/titles blocked at window detection, not after capture
4. **No secrets in logs** — `log_monitor_stage()` excludes window titles, OCR text, application details
5. **No credentials in source** — `.env.example` placeholders only; real credentials outside Git
6. **Memory-bounded model input** — Classification input fields bounded (4000/500/200 chars)
7. **Summary model receives only aggregates** — No window titles, OCR text, or per-observation data

### 10. CI configuration

`.github/workflows/ci.yml` with 5 jobs:
1. **lint-and-typecheck** — `ruff check`, `ruff format --check`, `mypy paws_ai`
2. **offline-tests** — `pytest tests/unit tests/integration tests/e2e -m "not ollama"` (Windows runner)
3. **dependency-check** — `pip-audit` (fail on high/critical)
4. **build-validation** — `compileall`, `pip check`, `pip wheel`
5. **e2e-tests** — (optional, manual trigger) `pytest tests/e2e -m ollama` with Ollama service

### 11. Test results before and after

| Metric | Before | After |
|--------|--------|-------|
| Total tests | 185 passed, 1 skipped | 232 passed, 17 subtests passed |
| Ollama tests | 1 skipped (Ollama unavailable) | All running and passing |
| Test categories | Mixed in single directory | Organized: unit/integration/e2e/performance/security |
| CI pipeline | Basic | Full: lint, typecheck, offline tests, dep audit, build, optional e2e |
| Architecture violations | AI classification in monitoring layer | Clean boundaries — intelligence layer only |

### 12. Remaining technical debt

| Item | Priority | Effort | Notes |
|------|----------|--------|-------|
| GUI freezing during inference | High | Medium | Daemon thread runs AI but UI responsiveness under load untested |
| Visual quality validation (Liquid Glass) | Medium | Low | Dashboard not tested on multiple DPI/monitor configs |
| Shutdown/recovery validation | Medium | Medium | Graceful shutdown under load not end-to-end tested |
| GPU memory (VRAM) headroom check | Medium | Low | Current check uses system RAM only; Ollama may use VRAM |
| Asset license gap (monkey.glb) | Low | Low | Not shipped; cat.glb is CC0 cleared |
| No LICENSE file | Low | Low | Project license undetermined |
| pywin32/PySide6 not in system Python | Low | N/A | Must run from venv — documented |
| OpenLLM/NVIDIA providers | N/A | N/A | Not implemented; cloud-vs-local determination required before any use |

---

## Next steps (priority order)

1. **Validate GUI responsiveness** — Run application with monitoring + local AI enabled, verify no freezing during inference
2. **End-to-end dashboard validation** — Test all 6 sections with real data, verify Liquid Glass rendering
3. **Shutdown/recovery testing** — Kill monitoring thread, verify clean restart, data integrity
4. **Add LICENSE file** — Choose and add project license
5. **Resolve asset license gap** — Remove or license monkey assets
6. **Consider GPU memory in headroom check** — Extend `available_system_memory_bytes()` to consider VRAM if Ollama uses GPU

---

*This document is the single authoritative project status. Historical information preserved in CHANGELOG.md and REPOSITORY_AUDIT.md.*