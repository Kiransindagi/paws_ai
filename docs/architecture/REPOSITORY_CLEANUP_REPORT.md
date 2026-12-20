# PAWS AI — Repository Cleanup & Engineering Standards Report

**Date:** 2026-12-20  
**Phase:** Day 2 / Part 1 (Read-Only Audit — zero files moved, modified, or deleted)  
**Verified against:** working tree on top of commit `49bf40f` (49 `.py` files in `paws_ai/`, 13,336 lines).

---

## 1. Complete Repository Inventory (10 Categories)

| Category | Paths | Notes |
|---|---|---|
| **Production code** | `paws_ai/**/*.py` (49 files, 13,336 lines), `paws_ai/rendering/web/{index.html,scene.js,animation_controller.js,camera_framing.js,scene.bundle.js}` | ALL 49 `.py` files are active; **0 top-level import cycles** |
| **Tests** | `tests/unit/` (7 files), `tests/integration/` (14 files), `tests/e2e/` (1 file), `paws_ai/rendering/test/*.test.js` (2 files) | 262 Python tests + 5 JS tests |
| **Documentation** | `README.md`, `PROJECT_STATUS.md`, `CHANGELOG.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `INSTALLATION.md`, `SECURITY.md`, `docs/{architecture,development,privacy}/*.md`, `docs/ASSET_LICENSES.md`, `docs/BUG_TRACKER.md`, `docs/FEATURE_STATUS.md`, `docs/TEST_REPORT.md` | Several older docs are stale (see §5) |
| **Assets (production)** | `assets/pet/cat.glb` (958 KB, CC0 1.0), `assets/pet/LICENSE.txt` | Used by `pet_widget.py:55` |
| **Configuration** | `pyproject.toml`, `.env.example`, `.gitignore`, `.github/workflows/ci.yml`, `.claude/settings.local.json`, `.continue/agents/new-config.yaml` | `.claude/` and `.continue/` are local editor configs |
| **Development scripts** | *(none)* | No `scripts/` directory or loose root `.py`/`.ps1` scripts exist |
| **Build & packaging** | `requirements.txt`, `requirements-monitoring.txt`, `paws_ai/rendering/package.json`, `paws_ai/rendering/package-lock.json` | Missing root `LICENSE` and `package-data` |
| **Experimental / abandoned** | `assets/pet_candidates/` (except `production-backup/`), `assets/monkey/monkey_idle.png` (862 B), `LIQUID_GLASS_REDESIGN_PLAN.md` (7.5 KB) | `monkey_idle.png` still referenced by `tests/unit/test_pet_widget.py:63`! |
| **Generated / caches** | `.venv/`, `__pycache__/`, `.pytest_cache/`, `.ruff_cache/`, `.mypy_cache/`, `paws_ai/rendering/node_modules/` | Correctly gitignored; do not commit |
| **Backups / historical** | `assets/pet_candidates/production-backup/`, `docs/archive/pre-audit-2026-12-20/`, `audit_report.md` (20.8 KB), `AUDIT_SUMMARY.md` (7.3 KB), `memory/audit-2026-12-17.md` (8.9 KB), `docs/phase4-architecture-audit.md` (8.4 KB) | Preserve backups; archive stale root audits under `docs/archive/` |

*Unnecessary root-level scripts:* **None found.** The root clutter consists of historical markdown reports, not scripts.

---

## 2. Duplicate, Unused & Deferred-Import Findings

### Unused symbols inside active modules (verified via repo-wide search)
| Symbol | File | References | Recommendation |
|---|---|---|---|
| `EmptyState` | `paws_ai/dashboard/components.py` | Definition only | Wire into Overview/Activity empty views during Day 2 dashboard redesign, or remove |
| `CategoryTrendWorker` | `paws_ai/dashboard/workers.py` | Definition only | Wire into Activity/Trends page during redesign, or remove |
| `ProductivityTrendWorker` | `paws_ai/dashboard/workers.py` | Definition only | Same as above |
| `RollingHistoryWorker` | `paws_ai/dashboard/workers.py` | Definition only | Same as above |
| `generate_analytics_report` | `paws_ai/analytics/engine.py` | Definition only | Keep if planned for CLI/export feature, otherwise remove |

### Duplicate implementations
| Duplicate | Files | Impact | Resolution |
|---|---|---|---|
| Card/stat widget sets | `GlassCard` / `StatCard` (inline in `dashboard/window.py`) vs `PremiumCard` / `MetricCard` (`dashboard/components.py`) | Dual styling, monkey-patched `.set_value`, MyPy errors | Consolidate into `dashboard/components/cards.py` |
| Design tokens | `_BG_*`, `_ACCENT_*`, `_FONT_FAMILY` duplicated in `window.py` and re-aliased as `_COMP_*` from `components.py` | Color drift and maintenance cost | Single `dashboard/themes/dark_glass.py` module |
| PaddleOCR result parser | `PaddleOCRRecognizer._result_payload` (`ocr.py`) called via deferred import from `ocr_worker.py:115` | Couples worker to legacy class | Extract standalone `extract_paddle_results()` helper |

### Deferred internal imports (12 total — 0 top-level cycles)
- `monitoring/database.py:525` → `paws_ai.analytics.engine` and `:529` → `paws_ai.taxonomy` (caused by `build_daily_summary()` living inside `storage/database.py` — resolved by moving it to `intelligence/summaries/builder.py`).
- `monitoring/ocr_worker.py:115` → `paws_ai.monitoring.ocr` (resolved by shared result-parsing helper).
- `dashboard/workers.py:115` → `paws_ai.dashboard.data` (move to top-level or clean fallback helper).
- `monitoring/service.py:25-32` → 8 monitoring modules inside `create_default_pipeline()` (**intentional** lazy loading so monitoring deps remain optional — **keep**).

---

## 3. Oversized Modules & Decomposition Plan

| Lines | Bytes | File | Recommended Split |
|---:|---:|---|---|
| **2,822** | 112,860 | `paws_ai/dashboard/window.py` | Split into thin shell (`< 400` lines) + `themes/` + `components/` + 6 `pages/` |
| 837 | 31,235 | `paws_ai/analytics/engine.py` | Acceptable; optionally split `serialization.py` and `reporting.py` |
| 798 | 31,404 | `paws_ai/intelligence/service.py` | Shrinks naturally once provider routing & memory check move to `AIProviderManager` + `resources.py` |
| 796 | 29,483 | `paws_ai/monitoring/ocr_worker.py` | Acceptable (self-contained `spawn` protocol); keep cohesive |
| 590 | 21,313 | `paws_ai/dashboard/workers.py` | Clean up unused trend workers or keep as `workers/manager.py` |
| 574 | 23,578 | `paws_ai/monitoring/database.py` | Drops ~55 lines after moving `build_daily_summary()` out |
| 537 | 22,207 | `paws_ai/monitoring/service.py` | Healthy size; no split needed |
| 529 | 19,255 | `paws_ai/behavior.py` | Healthy size |
| 528 | 19,406 | `paws_ai/dashboard/components.py` | Split into `cards.py`, `controls.py`, `timeline.py` during consolidation |

---

## 4. Naming Inconsistencies, Paths & Root Cleanup

### Naming inconsistencies
- Flat top-level modules (`pet_widget.py`, `behavior.py`, `pet_events.py`, `pet_preferences*.py`, `settings_dialog.py`, `retention_settings.py`) vs subpackaged domains (`monitoring/`, `intelligence/`, `dashboard/`, `analytics/`, `rendering/`).
- Generic `settings_dialog.py` appears at both root (pet) and `intelligence/`; `service.py` and `models.py` appear in both `monitoring/` and `intelligence/` (acceptable inside distinct domain packages).
- `LocalAIProvider` / `LocalAISettings` / `_check_ollama` imply Ollama-only — rename to provider-neutral names during Day 2 Part 2/3.

### Machine-specific path audit
- **Production `.py` files:** **0** hardcoded user/drive paths.
- **Docs & caches only:** `audit_report.md` (1 hit), `memory/audit-2026-12-17.md` (1 hit), `docs/development/DEVELOPMENT_SETUP.md` (2 hits: `E:\projects\PAWS AI`), `docs/archive/pre-audit-2026-12-20/` (4 hits), plus gitignored `.mypy_cache/`.

### Root directory & archive recommendations
| Action | Items | Rationale |
|---|---|---|
| **Archive to `docs/archive/`** | `audit_report.md`, `AUDIT_SUMMARY.md`, `LIQUID_GLASS_REDESIGN_PLAN.md`, `memory/audit-2026-12-17.md`, `docs/phase4-architecture-audit.md` | Historical snapshots superseded by `PROJECT_STATUS.md` & `DAY1_HANDOFF.md` |
| **Archive outside `assets/` (after review)** | `assets/pet_candidates/` (~9.5 MB incl. 2 zip archives, candidate GLBs, `evaluation.html/js`, `production-backup/`) | Zero production/test references; keep `production-backup/` safely archived |
| **Update test, then archive** | `assets/monkey/monkey_idle.png` (862 B, no license provenance) | Referenced by `tests/unit/test_pet_widget.py:63`; do NOT delete before updating test |
| **Refresh / rewrite** | `README.md`, `docs/BUG_TRACKER.md`, `docs/TEST_REPORT.md`, `docs/FEATURE_STATUS.md` | `README.md` still says dashboard is out of scope and cites `unittest discover` |
| **Add missing metadata** | Root `LICENSE` (MIT, matching `pyproject.toml`) | Required before any public release |

### MUST NOT REMOVE (Verified Active Dependencies)
- `assets/pet/cat.glb` + `assets/pet/LICENSE.txt` — production pet model (CC0 1.0).
- `paws_ai/rendering/web/scene.bundle.js` + `index.html` — runtime Three.js bundle (runs without Node.js).
- `paws_ai/rendering/package.json` + `package-lock.json` + `test/*.test.js` — rebuild & test pipeline for `scene.bundle.js`.
- `PaddleOCRRecognizer` (`paws_ai/monitoring/ocr.py`) — `_result_payload` reused by `ocr_worker.py` and tested by `test_monitoring.py`.
- `assets/monkey/monkey_idle.png` — until `tests/unit/test_pet_widget.py:63` is updated.
- `requirements.txt` and `requirements-monitoring.txt` — referenced by `INSTALLATION.md`, `README.md`, and `.github/workflows/ci.yml`.
- `docs/archive/pre-audit-2026-12-20/` and `assets/pet_candidates/production-backup/` — safety backups.

---

## 5. Professional Engineering Standards Audit

| Standard | Status | Finding |
|---|---|---|
| **Python packaging** | Partial | Has `pyproject.toml` (`setuptools`, Python `>=3.12`), but uses flat layout, lacks `package-data` for `web/`, lacks `gui-scripts`, lacks root `LICENSE` |
| **PEP 8 / Ruff** | Needs cleanup | **45 errors** (`32 E501`, `6 UP042`, `2 SIM102`, `1 SIM117`, `1 UP047`, `1 C401`, `1 F401`, `1 B905`); deprecated top-level `[tool.ruff]` keys |
| **Type annotations / MyPy** | Needs cleanup | **120+ errors** across 20 files (`63` in `dashboard/window.py` from monkey-patching and missing annotations) |
| **Dependency management** | Good | Clean core vs optional `monitoring` split; `opencv-contrib-python` & `numpy` pinned for Paddle stability; no unused cloud/vector deps |
| **Logging standards** | Good | Structured `stage=...` format in monitoring/OCR/dashboard with **zero raw screenshots, titles, or OCR text** logged |
| **Configuration management** | Partial | `PAWS_*` env vars + QSettings precedence fixed in Day 1; missing `core/paths.py` and UI visibility for active env overrides |
| **Error handling** | Good | Explicit domain errors (`LocalAIError`, `InvalidClassification`, `SummaryGenerationError`), OCR crash/timeout recovery, rule fallback |
| **Test organization** | Good | Standard `tests/{unit,integration,e2e}/` layout (262 Python + 5 JS); add `@pytest.mark.requires_ollama` / `requires_ocr` markers |
| **CI readiness** | Partial | `.github/workflows/ci.yml` covers lint, mypy, offline tests, `pip-audit`, build, optional Ollama E2E — currently red on Ruff/MyPy until cleaned |
| **Windows compatibility** | Strong | Win32 APIs, `spawn` OCR subprocess, parent-liveness watchdog, WAL mode, DPAPI credential plan; note `QTWEBENGINE_DISABLE_SANDBOX=1` for restricted CI |
| **Startup / shutdown** | Strong | Clean idempotent `shutdown()` on monitoring, OCR subprocess, intelligence, and dashboard `QThreadPool` (`rc=0` verified) |
| **Resource lifecycle** | Good | RAM-only frames, bounded IPC queues, `weakref.finalize`, per-call SQLite connections (`timeout=5.0`), 24 h / 40 d retention |
| **Documentation quality** | Mixed | Day 1 architecture/handoff docs are accurate and verified; `README.md`, `BUG_TRACKER.md`, `TEST_REPORT.md` are stale |
