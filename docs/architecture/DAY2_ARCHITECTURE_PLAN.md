# PAWS AI — Day 2 Architecture Plan

**Date:** 2026-12-20  
**Phase:** Day 2 / Part 1 (Read-Only Architecture & Planning)  
**Baseline:** Day 1 complete (`260` offline Python tests passed / `2` skipped / `0` failed, live Ollama `9/9`, live PaddleOCR `1/1` with `34.2 ms` max Qt stall, JS renderer `5/5`, app startup `rc=0`).  
**Companion docs:** [REPOSITORY_CLEANUP_REPORT.md](REPOSITORY_CLEANUP_REPORT.md), [AI_PROVIDER_DESIGN.md](AI_PROVIDER_DESIGN.md), [TECHNICAL_DEBT.md](TECHNICAL_DEBT.md).

---

## 1. Design Principles

1. **Adapt the target layout to real dependencies** — avoid empty placeholder packages (no empty `integrations/` or `config/` directories until needed) and avoid unnecessary single-file nesting.
2. **Preserve Day 1 working behavior** — keep `SubprocessOCRRecognizer`, `ActivityStore` WAL schema v2, `paws_ai/taxonomy.py`, `AnalyticsEngine`, and async `DashboardWorkerManager` behavior intact during migration.
3. **Break hidden layer violations** — move `build_daily_summary()` out of `monitoring/database.py` into `intelligence/summaries/` to eliminate the deferred `database -> analytics.engine` and `database -> taxonomy` imports.
4. **Centralize resource & path resolution** — create `core/paths.py` before moving packages into `src/paws_ai/` so `cat.glb`, WebEngine `web/`, and SQLite paths work both from a source checkout and from an installed wheel.
5. **Small, reversible steps** — commit the Day 1 baseline first, then migrate in atomic phases verified by the existing 262-test suite.

---

## 2. Proposed Target Directory Structure (`src/` Layout)

Adapted from the proposed layout to match PAWS AI's actual **49 Python modules (13,336 lines)**:

```text
PAWS-AI/
├── src/
│   └── paws_ai/
│       ├── __init__.py
│       ├── __main__.py
│       ├── app/
│       │   ├── bootstrap.py          # composition root (from app.py)
│       │   ├── tray.py               # QSystemTrayIcon wrapper
│       │   └── hotkeys.py            # pynput global hotkeys
│       ├── core/
│       │   ├── config.py             # Settings.from_environment()
│       │   ├── paths.py              # NEW: wheel-safe asset, web, & data-dir resolver
│       │   ├── taxonomy.py           # authoritative ActivityCategory & aliases
│       │   ├── credentials.py        # NEW: CredentialStore protocol (Win32 DPAPI + env)
│       │   └── diagnostics.py        # structured stage logger (no PII)
│       ├── monitoring/
│       │   ├── models.py             # WindowContext, CapturedFrame, OCRResult, ActivityObservation, MonitoringHealth
│       │   ├── service.py            # ActivityMonitoringController
│       │   ├── pipeline.py           # ActivityPipeline
│       │   ├── scheduler.py          # CaptureScheduler
│       │   ├── capture/
│       │   │   ├── screen.py         # MSSScreenCapture
│       │   │   ├── windows.py        # WindowsForegroundWindowProvider
│       │   │   ├── idle.py           # WindowsIdleDetector
│       │   │   └── vision.py         # OpenCVScreenChangeDetector
│       │   ├── ocr/
│       │   │   ├── processor.py      # OCRProcessor + PaddleOCRRecognizer
│       │   │   └── worker.py         # SubprocessOCRRecognizer (spawn worker)
│       │   └── privacy/
│       │       └── exclusions.py     # ExclusionPolicy (line-level redaction later)
│       ├── storage/
│       │   ├── database.py           # ActivityStore (SQLite WAL, schema v2/v3)
│       │   ├── retention.py          # RetentionManager
│       │   └── retention_settings.py # RetentionSettings + QSettings store
│       ├── intelligence/
│       │   ├── models.py             # ActivityClassification, InferenceStatus, ProductivityInsights
│       │   ├── service.py            # ActivityIntelligenceController
│       │   ├── settings.py           # AISettings + env/QSettings resolver
│       │   ├── settings_store.py     # QSettings persistence (NO API keys)
│       │   ├── settings_dialog.py    # Provider-neutral AI settings dialog
│       │   ├── providers/
│       │   │   ├── base.py           # NEW: AIProvider Protocol, AIRequest/Response, errors
│       │   │   ├── manager.py        # NEW: AIProviderManager (routing, consent, fallback)
│       │   │   ├── resources.py      # NEW: system RAM / optional VRAM probe & suitability
│       │   │   ├── ollama.py         # refactored from provider.py (loopback)
│       │   │   ├── openai_compat.py  # NEW (Part 3+): OpenAI, NVIDIA NIM, LM Studio, llama.cpp
│       │   │   └── gemini.py         # NEW (Part 3+): Google Gemini REST adapter
│       │   ├── classification/
│       │   │   ├── classifier.py     # rule engine + prompt + response validator
│       │   │   └── analyzer.py       # ProductivityAnalyzer -> PetEvents
│       │   ├── analytics/
│       │   │   └── engine.py         # AnalyticsEngine, DailyAnalytics, RollingHistory
│       │   ├── summaries/
│       │   │   └── builder.py        # build_daily_summary + SummaryPrompt + AI/local builders
│       │   └── memory/               # NEW (later): opt-in SQLite + NumPy embeddings
│       ├── dashboard/
│       │   ├── window.py             # thin shell: sidebar, stack, signals (< 400 lines)
│       │   ├── data.py               # DashboardData, DashboardSnapshot, DaySnapshot
│       │   ├── workers/
│       │   │   └── manager.py        # DashboardWorkerManager + QRunnable workers
│       │   ├── themes/
│       │   │   └── dark_glass.py     # single authoritative design-token + QSS module
│       │   ├── components/
│       │   │   ├── cards.py          # unified Card, StatCard, ConnectionStatus, InsightPanel
│       │   │   ├── controls.py       # GlassSwitch, GlassAccordion, GlassChip, PulseRing, StatusIndicator
│       │   │   ├── charts.py         # CategoryBarChart, DailyUsageChart, Sparkline
│       │   │   └── timeline.py       # ActivityTimeline, EmptyState
│       │   └── pages/
│       │       ├── overview.py
│       │       ├── activity.py
│       │       ├── ai_insights.py
│       │       ├── memory.py
│       │       ├── pet_studio.py
│       │       └── privacy.py
│       └── pet/
│           ├── widget.py             # PetWidget
│           ├── behavior.py           # BehaviorController
│           ├── events.py             # PetEvent enum
│           ├── preferences.py        # PetPreferences dataclass
│           ├── preferences_store.py  # QSettings store
│           ├── settings_dialog.py    # PetSettingsDialog
│           └── rendering/
│               ├── renderer.py       # PetModelView (QWebEngineView + loopback HTTP)
│               ├── package.json
│               ├── package-lock.json
│               ├── test/             # JS node --test suites
│               └── web/              # index.html, scene.js, animation_controller.js, camera_framing.js, scene.bundle.js
├── assets/
│   └── pet/
│       ├── cat.glb                   # CC0 1.0 production asset
│       └── LICENSE.txt
├── docs/
│   ├── architecture/
│   ├── development/
│   ├── privacy/
│   └── archive/                      # historical audits + pet candidate artifacts
├── scripts/                          # future dev/maintenance scripts (none required today)
├── tests/
│   ├── unit/
│   ├── integration/
│   └── e2e/
├── pyproject.toml
├── requirements.txt
├── requirements-monitoring.txt
├── README.md
├── LICENSE                           # TODO: confirm MIT text & add root LICENSE
├── .gitignore
└── .env.example
```

*Why `storage/repositories/` and `storage/migrations/` are deferred:* SQLite currently has 3 tables and 1 migration (`v1 -> v2`). Splitting `database.py` (574 lines) prematurely creates boilerplate without benefit; revisit only when schema v3 (`memory_embeddings`) arrives.

---

## 3. Old-Path → New-Path Migration Table (All 49 Python Modules)

| Current Path | Proposed Path | Key Note |
|---|---|---|
| `paws_ai/__init__.py`, `__main__.py` | `src/paws_ai/__init__.py`, `__main__.py` | Entry calls `paws_ai.app.bootstrap.main` |
| `paws_ai/app.py` | `src/paws_ai/app/bootstrap.py` | Composition root |
| `paws_ai/tray.py` | `src/paws_ai/app/tray.py` | — |
| `paws_ai/hotkeys.py` | `src/paws_ai/app/hotkeys.py` | — |
| `paws_ai/config.py` | `src/paws_ai/core/config.py` | Keep `PAWS_*` env var names stable |
| `paws_ai/taxonomy.py` | `src/paws_ai/core/taxonomy.py` | Single source of truth |
| `paws_ai/monitoring/diagnostics.py` | `src/paws_ai/core/diagnostics.py` | Shared across monitoring/intelligence/dashboard |
| *(new)* | `src/paws_ai/core/paths.py` | Asset/web/data path resolver |
| *(new)* | `src/paws_ai/core/credentials.py` | `CredentialStore` protocol |
| `paws_ai/monitoring/models.py` | `src/paws_ai/monitoring/models.py` | — |
| `paws_ai/monitoring/service.py` | `src/paws_ai/monitoring/service.py` | Lazy imports in `create_default_pipeline` preserved |
| `paws_ai/monitoring/pipeline.py` | `src/paws_ai/monitoring/pipeline.py` | — |
| `paws_ai/monitoring/scheduler.py` | `src/paws_ai/monitoring/scheduler.py` | — |
| `paws_ai/monitoring/capture.py` | `src/paws_ai/monitoring/capture/screen.py` | — |
| `paws_ai/monitoring/windows.py` | `src/paws_ai/monitoring/capture/windows.py` | — |
| `paws_ai/monitoring/idle.py` | `src/paws_ai/monitoring/capture/idle.py` | — |
| `paws_ai/monitoring/vision.py` | `src/paws_ai/monitoring/capture/vision.py` | — |
| `paws_ai/monitoring/ocr.py` | `src/paws_ai/monitoring/ocr/processor.py` | Extract shared `extract_paddle_results()` helper |
| `paws_ai/monitoring/ocr_worker.py` | `src/paws_ai/monitoring/ocr/worker.py` | Re-test Windows `spawn` import path! |
| `paws_ai/monitoring/exclusions.py` | `src/paws_ai/monitoring/privacy/exclusions.py` | — |
| `paws_ai/monitoring/database.py` | `src/paws_ai/storage/database.py` | Move `build_daily_summary()` out to `summaries/builder.py` |
| `paws_ai/monitoring/retention.py` | `src/paws_ai/storage/retention.py` | — |
| `paws_ai/retention_settings.py` | `src/paws_ai/storage/retention_settings.py` | — |
| `paws_ai/intelligence/models.py` | `src/paws_ai/intelligence/models.py` | — |
| `paws_ai/intelligence/service.py` | `src/paws_ai/intelligence/service.py` | Depend on `AIProviderManager`, not `LocalAIProvider` |
| `paws_ai/intelligence/settings.py` | `src/paws_ai/intelligence/settings.py` | Extend for provider selection & privacy mode |
| `paws_ai/intelligence/settings_store.py` | `src/paws_ai/intelligence/settings_store.py` | Never store API keys |
| `paws_ai/intelligence/settings_dialog.py` | `src/paws_ai/intelligence/settings_dialog.py` | Provider selector + consent UI |
| `paws_ai/intelligence/provider.py` | `src/paws_ai/intelligence/providers/ollama.py` | Plus new `base.py`, `manager.py`, `resources.py`, adapters |
| `paws_ai/intelligence/classifier.py` | `src/paws_ai/intelligence/classification/classifier.py` | — |
| `paws_ai/intelligence/analyzer.py` | `src/paws_ai/intelligence/classification/analyzer.py` | — |
| `paws_ai/analytics/engine.py` | `src/paws_ai/intelligence/analytics/engine.py` | Zero coupling to `provider.py` |
| `paws_ai/intelligence/summary.py` | `src/paws_ai/intelligence/summaries/builder.py` | Consolidates `build_daily_summary` + AI/local summaries |
| `paws_ai/dashboard/data.py` | `src/paws_ai/dashboard/data.py` | — |
| `paws_ai/dashboard/workers.py` | `src/paws_ai/dashboard/workers/manager.py` | Remove unused workers or wire to Analytics page |
| `paws_ai/dashboard/charts.py` | `src/paws_ai/dashboard/components/charts.py` | — |
| `paws_ai/dashboard/components.py` | `src/paws_ai/dashboard/components/*` | Merge with inline `window.py` widgets |
| `paws_ai/dashboard/window.py` | `src/paws_ai/dashboard/window.py` + `themes/` + `pages/*` | Break 2,822-line monolith into 6 pages + theme |
| `paws_ai/pet_widget.py` | `src/paws_ai/pet/widget.py` | Use `core.paths.pet_model_path()` |
| `paws_ai/behavior.py` | `src/paws_ai/pet/behavior.py` | — |
| `paws_ai/pet_events.py` | `src/paws_ai/pet/events.py` | — |
| `paws_ai/pet_preferences.py` | `src/paws_ai/pet/preferences.py` | — |
| `paws_ai/pet_preferences_store.py` | `src/paws_ai/pet/preferences_store.py` | — |
| `paws_ai/settings_dialog.py` | `src/paws_ai/pet/settings_dialog.py` | — |
| `paws_ai/rendering/renderer.py` | `src/paws_ai/pet/rendering/renderer.py` | Use `core.paths.web_root()` / `importlib.resources` |
| `paws_ai/rendering/web/*`, `test/*`, `package*.json` | `src/paws_ai/pet/rendering/...` | Declare in `package-data` |
| `paws_ai/analytics/__init__.py`, `dashboard/__init__.py`, `intelligence/__init__.py`, `monitoring/__init__.py`, `rendering/__init__.py` | Replaced by new subpackage `__init__.py` files | — |

---

## 4. Packaging, Import, Test & CI Implications

1. **`pyproject.toml` updates required during migration:**
   - `[tool.setuptools.packages.find]`: `where = ["src"]`, `include = ["paws_ai*"]`.
   - `[tool.setuptools.package-data]`: `"paws_ai" = ["pet/rendering/web/*"]` so wheels include `index.html` and `scene.bundle.js` (1.51 MB).
   - `[project.gui-scripts]`: `paws-ai = "paws_ai.app.bootstrap:main"`.
   - `[tool.pytest.ini_options]`: add `pythonpath = ["src"]` so `pytest` works both with and without editable install (`pip install -e .`).
   - `[tool.ruff.lint]`: move deprecated top-level `select` and `ignore` under `[tool.ruff.lint]`.
   - `[tool.mypy]`: set `mypy_path = "src"`, `packages = ["paws_ai"]`.
2. **Import changes:**
   - Every internal import moves to its canonical package path; temporary re-export shims are *not* recommended long-term (keep the migration atomic per package instead).
   - Eliminate deferred imports in `storage/database.py` (by relocating `build_daily_summary`) and `ocr/worker.py` (by moving `_result_payload` parsing into a tiny shared helper inside `ocr/processor.py` or `ocr/parsing.py`).
3. **CI (`.github/workflows/ci.yml`):**
   - Update `npm test --prefix paws_ai/rendering` → `src/paws_ai/pet/rendering`.
   - Add wheel-content smoke check verifying `pet/rendering/web/scene.bundle.js` and `index.html` are bundled.
   - Add `@pytest.mark.requires_ollama` and `@pytest.mark.requires_ocr` markers so offline CI skips cleanly without relying only on runtime `SkipTest`.

---

## 5. Qt, WebEngine & Asset-Loading Migration Risks

| Risk | Exact Current Location | Mitigation |
|---|---|---|
| **Broken `cat.glb` path after moving to `src/paws_ai/pet/`** | `paws_ai/pet_widget.py:52` uses `Path(__file__).resolve().parents[1] / "assets" / "pet" / "cat.glb"` | Create `core/paths.py::pet_model_path()` checking env override → `importlib.resources` → repo-root `assets/pet/cat.glb` fallback; add unit test |
| **Missing `index.html` / `scene.bundle.js` in wheel** | `paws_ai/rendering/renderer.py:17` uses `_WEB_ROOT = Path(__file__).resolve().parent / "web"` | Declare `[tool.setuptools.package-data]` AND validate via `python -m build` inspection |
| **Broken `monkey_idle.png` test** | `tests/unit/test_pet_widget.py:63` asserts `project_root / "assets" / "monkey" / "monkey_idle.png"` | Update test to use `cat.glb` or a synthetic in-memory `QPixmap` before archiving `assets/monkey/` |
| **Windows `spawn` OCR worker pickle paths** | `paws_ai/monitoring/ocr_worker.py` uses top-level `_ocr_worker_main` | Re-run `test_ocr_worker.py` and `test_ocr_live.py` immediately after moving `ocr_worker.py` |
| **Cross-thread Qt signal regressions** | `app.py` wires `monitoring` ↔ `intelligence` ↔ `pet` ↔ `dashboard` | Keep `bootstrap.py` minimal and verify via `test_end_to_end_monitoring_to_dashboard_workflow` |
| **Large single-PR blast radius** | Dirty working tree on top of `49bf40f` | **Mandatory prerequisite:** commit Day 1 baseline BEFORE moving any file |

---

## 6. Universal AI Provider, Resource & Privacy Overview

Full specifications live in [AI_PROVIDER_DESIGN.md](AI_PROVIDER_DESIGN.md). Summary:
- **`AIProvider` Protocol** + **`AIProviderManager`** decouples classification, summaries, insights, and future embeddings from Ollama.
- **Capability negotiation** (`text_generation`, `structured_json`, `embeddings`, `model_inventory`, `local_execution`) prevents runtime surprises across cloud (OpenAI, Gemini, NVIDIA NIM, custom) and local (Ollama, LM Studio, llama.cpp, custom) adapters.
- **Resource-aware gating** dynamically inspects available RAM, model size, estimated KV-cache overhead, and optional VRAM — never auto-loads large local models, and supports 4 GB RAM no-GPU PCs cleanly via **Cloud AI (opt-in)** or **rule-based + deterministic analytics mode**.
- **Security:** OS-backed `CredentialStore` (Windows Credential Manager / DPAPI via Win32 `CredWriteW`), zero plaintext keys in SQLite or QSettings, explicit Cloud Privacy Consent gate, and hard Local-Only Privacy Mode.

---

## 7. Recommended Day 2 Implementation Sequence

| Phase | Scope | Complexity | Depends On | Parallelizable With |
|---|---|---|---|---|
| **2.0** | Commit verified Day 1 working tree; add root `LICENSE`; archive root/pet clutter | Low | Approval | — |
| **2.1** | Create `core/paths.py` + `core/credentials.py` + migrate `pyproject.toml` to `src/` layout (**no logic changes**) | Medium | 2.0 | — |
| **2.2** | Implement `AIProvider` Protocol, `AIProviderManager`, `resources.py`, refactor Ollama adapter (keep existing behavior) | Medium | 2.1 | Dashboard consolidation |
| **2.3** | Consolidate Dashboard tokens/components & split `window.py` into 6 page modules + clear 63 MyPy errors | High | 2.1 | 2.2, 2.4 |
| **2.4** | Add `openai_compat.py` (OpenAI, NVIDIA NIM, LM Studio, llama.cpp) + `gemini.py` + Cloud Consent UI + rule/OCR improvements | Medium–High | 2.2 | 2.3 |
| **2.5** | Dashboard visual redesign & UX polish (live badges, provider switcher, resource-aware recommendations) | High | 2.3, 2.4 | Pet polish |
| **2.6** | Opt-in semantic memory (`storage` v3 `memory_embeddings` + NumPy cosine similarity via `provider.embed()`) | Medium | 2.2 | 2.5 |
| **2.7** | Full Ruff/MyPy cleanup, CI marker fixes, wheel validation, updated `README.md` & release checklist | Medium | 2.1–2.6 | Ongoing |
