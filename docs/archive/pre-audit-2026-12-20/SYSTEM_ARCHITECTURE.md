# PAWS AI — System Architecture

**Version:** 2026-12-19
**Status:** Documented (matches implemented codebase)

---

## High-Level Architecture

PAWS AI is a local-first Windows desktop companion application built with Python 3.12+, PySide6 (Qt), Qt WebEngine, Three.js, SQLite, PaddleOCR, and local Ollama AI.

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                           PAWS AI Application                                │
├─────────────────────────────────────────────────────────────────────────────┤
│  ┌─────────────┐  ┌──────────────┐  ┌────────────────┐  ┌───────────────┐  │
│  │   Pet UI    │  │  Dashboard   │  │   Tray/Menu    │  │  Global       │  │
│  │  (3D Cat)   │  │  (6 sections)│  │  (System Tray) │  │  Hotkeys      │  │
│  └──────┬──────┘  └──────┬───────┘  └───────┬────────┘  └───────┬───────┘  │
│         │                │                   │                   │          │
│         └────────────────┴───────────────────┴───────────────────┘          │
│                                  │                                          │
│                    ┌─────────────▼─────────────┐                           │
│                    │      App Orchestrator     │                           │
│                    │     (paws_ai/app.py)      │                           │
│                    └─────────────┬─────────────┘                           │
│                                  │                                          │
│        ┌─────────────────────────┼─────────────────────────┐               │
│        ▼                         ▼                         ▼               │
│ ┌─────────────┐         ┌───────────────┐         ┌─────────────────┐    │
│ │  Monitoring │         │  Intelligence │         │    Pet Engine   │    │
│ │  Controller │◄───────►│  Controller   │────────►│  (Behavior +    │    │
│ │  (service)  │  obs    │  (service)    │ events  │   Renderer)     │    │
│ └──────┬──────┘         └───────┬───────┘         └────────┬────────┘    │
│        │                        │                          │              │
│        ▼                        ▼                          ▼              │
│ ┌─────────────┐         ┌───────────────┐         ┌─────────────────┐    │
│ │  Pipeline   │         │  Classifier + │         │  WebEngine +    │    │
│ │  (capture,  │         │  Analyzer +   │         │  Three.js       │    │
│ │   OCR, etc) │         │  Summary Gen  │         │  (Renderer)     │    │
│ └──────┬──────┘         └───────┬───────┘         └─────────────────┘    │
│        │                        │                                          │
│        ▼                        ▼                                          │
│ ┌─────────────┐         ┌───────────────┐                                 │
│ │  SQLite DB  │         │  Local AI     │                                 │
│ │  (Activity  │         │  (Ollama @    │                                 │
│ │   Store)    │         │  127.0.0.1)   │                                 │
│ └─────────────┘         └───────────────┘                                 │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## Module Responsibilities

### Core Application (`paws_ai/`)

| Module | Responsibility |
|--------|----------------|
| `app.py` | QApplication entry point, creates all controllers, wires signals |
| `config.py` | Settings dataclass, environment variable parsing and validation |
| `tray.py` | System tray icon and menu (pet visibility, monitoring, settings, quit) |
| `hotkeys.py` | Global hotkey listener via `pynput` (Ctrl+Alt+P, Ctrl+Alt+Q) |
| `settings_dialog.py` | Qt dialogs for pet preferences and local AI settings |

### Monitoring (`paws_ai/monitoring/`)

| Module | Responsibility |
|--------|----------------|
| `service.py` | `ActivityMonitoringController(QObject)` — daemon thread lifecycle, pause/resume/shutdown, SQLite persistence, retention maintenance |
| `pipeline.py` | `ActivityPipeline.poll()` — idle detection, foreground window, exclusion check, capture, change detection, OCR, observation emission |
| `capture.py` | `MSSScreenCapture` — desktop pixel capture via MSS within foreground window bounds |
| `windows.py` | `WindowsForegroundWindowProvider` — Win32 API for foreground window metadata (process, title, bounds) |
| `idle.py` | `WindowsIdleDetector` — Win32 `GetLastInputInfo` for user idle time |
| `vision.py` | `OpenCVScreenChangeDetector` — perceptual hash / pixel-diff for change detection |
| `ocr.py` | `OCRProcessor` + `PaddleOCRRecognizer` — text extraction + credential pattern suppression |
| `exclusions.py` | `ExclusionPolicy` — process-name and window-title exclusion rules |
| `scheduler.py` | `CaptureScheduler` — adaptive intervals (base, max, idle) with unchanged-screen backoff |
| `database.py` | `ActivityStore` — SQLite operations, schema v2, WAL mode, retention (24h detail / 40-day summary) |
| `retention.py` | `RetentionManager` + `SummaryGenerator` — background cleanup, summary job queue with retry/failed states |
| `models.py` | Dataclasses: `WindowContext`, `CapturedFrame`, `OCRResult`, `ActivityObservation` |
| `diagnostics.py` | `log_monitor_stage()` — structured stage logging for observability |

### Intelligence (`paws_ai/intelligence/`)

| Module | Responsibility |
|--------|----------------|
| `service.py` | `ActivityIntelligenceController(QObject)` — daemon thread, bounded queue (32), 600s cache, cooldown, memory headroom check, cancellation on pause |
| `classifier.py` | `ActivityClassifier` — rule-first classification + optional model path; builds bounded model input; validates model response |
| `provider.py` | `LocalAIProvider` — Ollama loopback client (`127.0.0.1:11434` only); `chat_json()`, `check_runtime()`, `available_system_memory_bytes()` |
| `analyzer.py` | `ProductivityAnalyzer` — in-memory signals from classified observations; generates `PetEvent` signals |
| `summary.py` | `SummaryPrompt` — privacy-bounded daily summary generation with optional AI recommendations; `validate_recommendations()` |
| `settings.py` | `LocalAISettings` — model, interval, threshold, OCR enable, insights enable; persisted in Qt settings |
| `settings_dialog.py` | `LocalAISettingsDialog` — UI for local AI preferences with runtime status |
| `models.py` | Enums/dataclasses: `ActivityCategory`, `ClassificationSource`, `ProductivitySignal`, `ActivityClassification`, `ClassifiedObservation`, `ProductivityInsights`, `FocusPeriod` |
| `pet_events.py` | `PetEvent` — typed productivity events for pet behavior controller |

### Dashboard (`paws_ai/dashboard/`)

| Module | Responsibility |
|--------|----------------|
| `data.py` | `DashboardData` — reads `ActivityStore`, computes `DashboardSnapshot` with `DaySnapshot` |
| `window.py` | `DashboardWindow(QMainWindow)` — Liquid Glass UI, 6 sections, `DashboardWorkerManager` (QThreadPool) |
| `components.py` | Reusable UI widgets: `MetricCard`, `StatusIndicator`, `InsightPanel`, `ChartCard`, `Sparkline` |
| `charts.py` | `ActivityChart`, `CategoryChart`, `TrendChart`, `Sparkline` (Qt Charts / custom paint) |
| `renderer.py` | Liquid Glass styling helpers, glassmorphism paint utilities |

### Analytics (`paws_ai/analytics/`)

| Module | Responsibility |
|--------|----------------|
| `engine.py` | `AnalyticsEngine` — `compute_daily_analytics()`, `compute_rolling_history()`; `DailyAnalytics`, `WorkSession`, `ContextSwitch`, `IdlePeriod`, `RollingHistory`, `DistractionScore` |

### Pet (`paws_ai/pet/`)

| Module | Responsibility |
|--------|----------------|
| `widget.py` | `PetWidget` — frameless always-on-top transparent window, dragging, screen-edge clamping |
| `behavior.py` | `BehaviorController` — state machine (idle, walk, jump, sleep, think, work, excited), personality weights, pose generation |
| `renderer.py` | `Renderer` — Qt WebEngine page serving Three.js bundle, GLB model, WebSocket/channel for pose updates |
| `preferences.py` | `PetPreferences` — Qt settings persistence for behavior personality, frequencies, sensitivities |

### Platform (`paws_ai/platform/`)

| Module | Responsibility |
|--------|----------------|
| `windows.py` | Win32 API wrappers: foreground window, idle time, process info, DPI awareness |

### Utilities (`paws_ai/utils/`)

| Module | Responsibility |
|--------|----------------|
| `logging.py` | Logging configuration: rotating files, structured context, sensitive data redaction |

---

## Data Flow

### Monitoring Pipeline (per poll cycle)

```
poll()
  ├─ idle_detector.get_idle_seconds() → if idle: emit idle observation, return
  ├─ window_provider.get_foreground() → if none: emit "stop" observation, return
  ├─ exclusion_policy.should_exclude(window) → if excluded: emit excluded observation, return
  ├─ capture.capture(window.bounds) → CapturedFrame
  ├─ change_detector.has_changed(frame) → if unchanged: emit unchanged observation, return
  ├─ ocr.process(frame) → OCRResult (with credential suppression flag)
  └─ emit ActivityObservation(unclassified) → intelligence controller classifies async
```

### Intelligence Classification (async, off UI thread)

```
ActivityIntelligenceController._worker_loop()
  ├─ queue.get() → ClassifiedObservation request
  ├─ memory_headroom_check() → if insufficient: rule-only classification
  ├─ cache.lookup(observation) → if hit: emit cached classification
  ├─ classifier.classify(observation) 
  │    ├─ rule_based_classify() → always runs, produces base classification
  │    └─ if local_ai_enabled and model_available and ocr_allowed:
  │         ├─ provider.chat_json(prompt) → structured JSON response
  │         └─ classifier.from_model_response() → validated classification
  ├─ cache.store(observation, classification)
  ├─ analyzer.feed(classified_observation) → may emit PetEvent
  └─ emit classification_completed / insights_updated signals
```

### Daily Summary Generation (retention thread)

```
RetentionManager.run(now)
  ├─ find days needing summary (detail records exist, no summary yet)
  ├─ for each day:
  │    ├─ store.get_observations_for_day(day)
  │    ├─ build_local_summary(observations) → aggregate counts/durations
  │    ├─ if local_ai_enabled:
  │    │    ├─ provider.chat_json(summary_prompt) → recommendations JSON
  │    │    └─ validate_recommendations() → bounded, safe
  │    ├─ store.add_daily_summary(day, local_summary, ai_summary, model_name, status)
  │    └─ if summary committed: delete detail records for that day
  └─ schedule next maintenance run
```

---

## Threading Model

| Thread | Components | Purpose |
|--------|------------|---------|
| **Main (Qt)** | `QApplication`, `PetWidget`, `DashboardWindow`, `PetTray`, `GlobalHotkeys`, `ActivityMonitoringController` (signals), `ActivityIntelligenceController` (signals) | UI, event loop, signal emission |
| **Monitoring Daemon** | `ActivityMonitoringController._run()` → `ActivityPipeline.poll()` | Capture, OCR, observation emission (blocking I/O) |
| **Intelligence Daemon** | `ActivityIntelligenceController._worker_loop()` → `LocalAIProvider.chat_json()` | AI inference, classification, analysis (CPU/GPU bound) |
| **Retention Daemon** | `RetentionManager` (called from monitoring thread) | SQLite maintenance, summary generation, cleanup |
| **QThreadPool Workers** | `DashboardWorkerManager` → `DashboardData` methods | Dashboard data computation (off UI thread) |

**Key invariants:**
- All Qt objects live on main thread; signals cross thread boundaries safely
- Monitoring and intelligence daemons are `daemon=True` — exit with process
- Bounded queues (max 32) prevent unbounded memory growth
- Cancellation tokens propagate on pause/shutdown

---

## AI Provider Architecture

### LocalAIProvider (Ollama only)

```
LocalAIProvider
  ├─ check_runtime() → GET http://127.0.0.1:11434/api/tags
  ├─ chat_json(model, messages, schema) → POST /api/chat
  │    └─ params: format=json, stream=false, think=false, keep_alive=30s, temp=0.0, num_ctx=2048, num_predict=180
  ├─ cancel_current_request() → abort in-flight request
  ├─ available_system_memory_bytes() → psutil.virtual_memory().available
  └─ delete_model(name) → DELETE /api/delete
```

**Constraints (enforced in code):**
- Only `127.0.0.1:11434` (fixed loopback, no config override)
- No authentication, no API keys
- Request timeout: 30s
- Max context: 2048 tokens, max output: 180 tokens
- Temperature 0.0 (deterministic)
- Memory preflight: `model.size_bytes + 1 GiB <= available_memory`

### Models Used

| Purpose | Model | Parameters |
|---------|-------|------------|
| Pipeline classification (per-observation) | `qwen3:0.6b` | `chat_json(model_name="qwen3:0.6b")` |
| Daily summary recommendations | `qwen3:8b` (default) | `LocalAISettings.model_name` |
| User-selectable | Any installed Ollama model | Via `LocalAISettingsDialog` |

**No other providers exist.** OpenLLM and NVIDIA integrations are not implemented. Any future provider must meet the same loopback-only, no-secrets, memory-preflight requirements.

---

## Privacy Architecture

### Data Minimization Layers

```
┌─────────────────────────────────────────────────────────────────┐
│                    CAPTURE LAYER (monitoring)                    │
│  • MSS captures foreground window bounds only                    │
│  • ExclusionPolicy blocks sensitive processes/titles BEFORE     │
│    capture occurs                                                │
│  • Idle periods: metadata only, no pixel capture                 │
└──────────────────────────┬──────────────────────────────────────┘
                           │ CapturedFrame (pixels in memory only)
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│                      OCR LAYER (monitoring)                      │
│  • PaddleOCR extracts text                                       │
│  • Credential suppression: password, api_key, jwt, github_token,│
│    sk- keys, bearer tokens → OCRResult.suppressed_sensitive_content│
│  • OCR text bounded to 200 chars for classification              │
└──────────────────────────┬──────────────────────────────────────┘
                           │ OCRResult (text, confidence, suppressed flag)
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│                  CLASSIFICATION LAYER (intelligence)             │
│  • Model input: app name (≤4000), window title (≤500),          │
│    OCR text (≤200), timestamp, prior category                   │
│  • NO screenshots, NO per-observation records to summary model  │
│  • Rule-based always runs; model only for ambiguous cases       │
└──────────────────────────┬──────────────────────────────────────┘
                           │ ClassifiedObservation
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│                    SUMMARY LAYER (intelligence)                  │
│  • Model input: daily aggregates ONLY (counts, durations,       │
│    category breakdowns, productivity signals)                   │
│  • NO window titles, NO OCR text, NO per-observation data       │
│  • Recommendations validated: max 5 items, string only,         │
│    bounded length                                                │
└─────────────────────────────────────────────────────────────────┘
```

### Retention Policy (Enforced in SQLite)

| Data Type | Retention | Deletion Trigger |
|-----------|-----------|------------------|
| Detailed observations (including OCR text) | 24 hours rolling | After daily summary committed |
| Daily aggregate summaries | 40 days from generation | After 40 days |
| Screenshots | Never stored | N/A (memory only) |
| Embeddings/vectors | Never stored | N/A |

---

## Security Boundaries

| Boundary | Enforcement |
|----------|-------------|
| **Network** | Ollama requests only to `127.0.0.1:11434`; no other outbound connections |
| **Secrets** | No API keys in code, config, or logs; `.env.example` placeholders only |
| **Logs** | `log_monitor_stage()` excludes window titles and OCR text; structured context only |
| **Database** | Local SQLite in `%LOCALAPPDATA%\PAWS AI\`; no cloud sync |
| **Memory** | Screenshots in RAM only during pipeline poll; released after OCR |
| **Model Input** | Bounded fields (app 4000, title 500, OCR 200 chars); no file paths, no commands |

---

## Configuration System

### Environment Variables (all optional, with defaults)

```bash
# Monitoring (opt-in)
PAWS_MONITORING_ENABLED=0
PAWS_CAPTURE_INTERVAL_SECONDS=5
PAWS_MAX_CAPTURE_INTERVAL_SECONDS=60
PAWS_IDLE_THRESHOLD_SECONDS=120
PAWS_IDLE_INTERVAL_SECONDS=60

# Retention
PAWS_DETAIL_RETENTION_HOURS=24
PAWS_SUMMARY_RETENTION_DAYS=40
PAWS_ACTIVITY_DATABASE=%LOCALAPPDATA%\PAWS AI\activity.sqlite3
PAWS_DATA_DIR=%LOCALAPPDATA%\PAWS AI

# Privacy
PAWS_EXCLUDED_PROCESSES=  # comma-separated, extends built-in list
PAWS_SENSITIVE_TITLE_TERMS=  # comma-separated, extends built-in list

# Local AI (opt-in)
PAWS_LOCAL_AI_ENABLED=0
PAWS_LOCAL_AI_MODEL=qwen3:8b
PAWS_LOCAL_AI_INTERVAL_SECONDS=60
PAWS_LOCAL_AI_CONFIDENCE_THRESHOLD=0.7
PAWS_LOCAL_AI_OCR_ENABLED=1
PAWS_LOCAL_AI_INSIGHTS_ENABLED=1

# Hotkeys (pynput format)
PAWS_HOTKEY_TOGGLE=<ctrl>+<alt>+p
PAWS_HOTKEY_QUIT=<ctrl>+<alt>+q

# Pet movement
PAWS_MOVEMENT_SPEED=85
PAWS_MOVEMENT_INTERVAL_MS=16
```

### Settings Precedence

1. Environment variables (highest)
2. Qt settings (persisted user preferences)
3. Hardcoded defaults (lowest)

---

## Database Schema (SQLite, WAL mode)

```sql
-- Schema version 2
CREATE TABLE observations (
    id INTEGER PRIMARY KEY,
    timestamp TEXT NOT NULL,           -- ISO8601 with timezone
    duration_seconds REAL NOT NULL,
    application TEXT NOT NULL,
    window_title TEXT NOT NULL,
    category TEXT NOT NULL,            -- ActivityCategory enum value
    confidence REAL NOT NULL,          -- 0.0 to 1.0
    ocr_text TEXT,                     -- suppressed if sensitive
    ocr_confidence REAL,               -- 0.0 to 1.0
    source TEXT NOT NULL,              -- ClassificationSource enum value
    productivity_signal TEXT NOT NULL  -- ProductivitySignal enum value
);

CREATE TABLE daily_summaries (
    id INTEGER PRIMARY KEY,
    date TEXT NOT NULL UNIQUE,         -- YYYY-MM-DD
    total_seconds REAL NOT NULL,
    active_seconds REAL NOT NULL,
    idle_seconds REAL NOT NULL,
    category_breakdown TEXT NOT NULL,  -- JSON: {"coding": 3600, ...}
    productive_seconds REAL NOT NULL,
    neutral_seconds REAL NOT NULL,
    unproductive_seconds REAL NOT NULL,
    work_sessions INTEGER NOT NULL,
    context_switches INTEGER NOT NULL,
    idle_periods INTEGER NOT NULL,
    distraction_score REAL NOT NULL,
    ai_summary_text TEXT,
    ai_recommendations TEXT,           -- JSON array
    ai_model_name TEXT,
    ai_status TEXT NOT NULL,           -- "success" | "fallback" | "disabled" | "failed"
    created_at TEXT NOT NULL
);

CREATE TABLE summary_jobs (
    id INTEGER PRIMARY KEY,
    day TEXT NOT NULL,
    status TEXT NOT NULL,              -- "pending" | "running" | "done" | "failed"
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
```

---

## Testing Strategy

| Category | Location | Run Command | Dependencies |
|----------|----------|-------------|--------------|
| Unit | `tests/unit/` | `pytest tests/unit -m "not ollama"` | None (mocked) |
| Integration | `tests/integration/` | `pytest tests/integration -m "not ollama"` | SQLite, mocked Ollama |
| E2E | `tests/e2e/` | `pytest tests/e2e -m "not ollama"` | Full stack, mocked Ollama |
| Live Ollama | `tests/integration/`, `tests/e2e/` | `pytest -m ollama` | Running Ollama @ 11434 |
| Performance | `tests/performance/` | `pytest tests/performance` | Optional |
| Security | `tests/security/` | `pytest tests/security` | Optional |

**CI runs:** unit + offline integration (no Ollama required). Live Ollama tests are optional.

---

## Implemented vs. Planned

| Feature | Status |
|---------|--------|
| 3D desktop pet (Vuena cat) | ✅ Implemented |
| Pet behavior states + personality | ✅ Implemented |
| Global hotkeys | ✅ Implemented |
| System tray menu | ✅ Implemented |
| Opt-in monitoring (off by default) | ✅ Implemented |
| Foreground window detection | ✅ Implemented |
| Screen capture (MSS) | ✅ Implemented |
| Screen change detection | ✅ Implemented |
| Local OCR (PaddleOCR) | ✅ Implemented |
| Credential suppression in OCR | ✅ Implemented |
| Privacy exclusions (process/title) | ✅ Implemented |
| SQLite storage + WAL | ✅ Implemented |
| Retention (24h/40d) | ✅ Implemented |
| Daily aggregate summaries | ✅ Implemented |
| Rule-based classification | ✅ Implemented |
| Local Ollama inference | ✅ Implemented |
| Memory headroom preflight | ✅ Implemented |
| Classification cache + cooldown | ✅ Implemented |
| Productivity signals + PetEvent | ✅ Implemented |
| Daily AI summary + recommendations | ✅ Implemented |
| Analytics engine (daily + rolling) | ✅ Implemented |
| Dashboard (6 sections, Liquid Glass) | ✅ Implemented |
| Dashboard background workers | ✅ Implemented |
| Memory delete (single day / all) | ✅ Implemented |
| Privacy delete (all data) | ✅ Implemented |
| OpenLLM provider | ❌ Not implemented |
| NVIDIA provider | ❌ Not implemented |
| Cloud AI providers | ❌ Not implemented (by design) |
| Weekly/monthly AI summaries | ❌ Not implemented |
| Permanent embeddings | ❌ Not implemented (by design) |
| Screenshot storage | ❌ Not implemented (by design) |

---

## Technical Debt & Known Gaps

1. **GUI freezing during inference** — Intelligence runs in daemon thread but real-world responsiveness under load not validated
2. **Visual quality validation** — Liquid Glass dashboard not tested on multiple DPI/monitor configurations
3. **Shutdown/recovery validation** — Graceful shutdown under load not end-to-end tested
4. **Memory pressure behavior** — Headroom check uses `psutil` but GPU memory (VRAM) not considered for Ollama
5. **Asset license gap** — `monkey.glb` / `monkey_idle.png` lack license provenance (not shipped)
6. **No LICENSE file** — Project license undetermined
7. **pywin32/PySide6 not in system Python** — Must run from venv
8. **OpenLLM/NVIDIA providers** — Not implemented; cloud-vs-local determination required before any use

---

## Related Documents

- [REPOSITORY_AUDIT.md](REPOSITORY_AUDIT.md) — Full codebase audit with debt inventory
- [TEST_STRATEGY.md](../development/TEST_STRATEGY.md) — Test categories, execution, coverage
- [DEVELOPMENT_SETUP.md](../development/DEVELOPMENT_SETUP.md) — Local development guide
- [PRIVACY_MODEL.md](../privacy/PRIVACY_MODEL.md) — Privacy architecture and data handling