# PAWS AI — Day 2 / Part 2 Migration Report

**Date:** 2026-12-20  
**Scope:** Safe Day 1 git checkpoint, `src/paws_ai/` package migration, centralized resource paths (`core/paths.py`), Python packaging (`pyproject.toml` + wheel validation), controlled `build_daily_summary()` extraction, and historical doc archiving.  
**Boundaries honored:** Zero new AI providers, no dashboard redesign, no embeddings, no root `LICENSE` added (pending owner approval), no existing user data modified.

---

## 1. Git Checkpoint Status
- **Branch:** `main`
- **Day 1 Checkpoint Commit:** `2dd5dd7` — `Checkpoint: Day 1 stabilization, OCR isolation, analytics repair, and Day 2 audit` (`68` files changed, `+8,646 / -1,266`).
- **Safety:** Zero credentials, `.env`, `.sqlite3`, caches, or `node_modules` staged. No destructive git commands used.
- **Previous commit preserved:** `49bf40f` (`Backup: initial repository state before standardization`).

## 2. Old vs. New Directory Structure
- **Old:** flat root `paws_ai/` (`49` `.py` files across `analytics/`, `dashboard/`, `intelligence/`, `monitoring/`, `rendering/` + flat pet/config/tray modules).
- **New:** conventional `src/paws_ai/` (`60` `.py` files incl. `core/paths.py` and `10` new subpackage `__init__.py` markers):
  - `src/paws_ai/app/` (`bootstrap.py`, `tray.py`, `hotkeys.py`)
  - `src/paws_ai/core/` (`config.py`, `paths.py`, `taxonomy.py`, `diagnostics.py`)
  - `src/paws_ai/monitoring/` (`models.py`, `pipeline.py`, `scheduler.py`, `service.py`, `capture/{screen,windows,idle,vision}.py`, `ocr/{processor,worker}.py`, `privacy/exclusions.py`)
  - `src/paws_ai/storage/` (`database.py`, `retention.py`, `retention_settings.py`)
  - `src/paws_ai/intelligence/` (`models.py`, `service.py`, `settings*.py`, `analytics/engine.py`, `classification/{analyzer,classifier}.py`, `providers/ollama.py`, `summaries/builder.py`)
  - `src/paws_ai/dashboard/` (`charts.py`, `components.py`, `data.py`, `window.py`, `workers.py`)
  - `src/paws_ai/pet/` (`behavior.py`, `events.py`, `preferences*.py`, `settings_dialog.py`, `widget.py`, `rendering/{renderer.py,web/,test/,package*.json}`)
- Leftover empty root `paws_ai/` removed so it cannot shadow `src/paws_ai/`.

## 3. Migration Mapping & Counts
- **Python modules migrated:** **49** original modules moved via `git mv` (history preserved) + **1** new module (`core/paths.py`) + **10** new subpackage `__init__.py` markers = **60** files under `src/paws_ai/` (`59` importable modules + `__main__.py`).
- **Asset/JS files moved:** `rendering/package.json`, `rendering/package-lock.json`, `rendering/web/*`, `rendering/test/*` → `src/paws_ai/pet/rendering/...` (untracked `node_modules` relocated to match).

## 4. Import & Dependency Changes
- **170** import and string-literal `patch()` / `assertLogs()` replacements applied across **46** files (longest-prefix-first).
- Verified **`59/59`** modules import cleanly, **`0`** top-level import cycles.
- Phase 5 checkpoint ran **before** extracting `build_daily_summary()`: **`260 passed, 2 skipped, 0 failed`**.

## 5. Centralized Resource Path Management (`src/paws_ai/core/paths.py`)
- `data_dir()` / `default_activity_database_path()` preserve `%LOCALAPPDATA%\PAWS AI\activity.sqlite3` and honor `PAWS_DATA_DIR`.
- `assets_dir()` / `pet_model_path()` resolve via `PAWS_ASSETS_DIR` override → checkout root discovery (walking ancestors for `assets/pet/cat.glb`, zero hardcoded `parents[n]`) → installed `<sys.prefix>/share/paws_ai/assets`.
- `renderer_web_dir()` / `renderer_html_path()` / `renderer_bundle_path()` resolve via `importlib.resources.files("paws_ai.pet.rendering").joinpath("web")`.
- Wired into `core/config.py`, `pet/widget.py`, and `pet/rendering/renderer.py`. Covered by new `tests/unit/test_paths.py` (4 tests).

## 6. Packaging Configuration (`pyproject.toml`, `.gitignore`, CI)
- `package-dir = {"" = "src"}`, `packages.find.where = ["src"]`.
- `[tool.setuptools.package-data]`: `"paws_ai.pet.rendering" = ["web/*.html", "web/*.js"]`.
- `[tool.setuptools.data-files]`: `"share/paws_ai/assets/pet" = ["assets/pet/cat.glb", "assets/pet/LICENSE.txt"]`.
- `[project.gui-scripts]`: `paws-ai = "paws_ai.app.bootstrap:main"` (verified `.venv\Scripts\paws-ai.exe` exists).
- Migrated deprecated top-level Ruff keys to `[tool.ruff.lint]`; added `pythonpath = ["src"]` to pytest; updated `mypy_path = "src"`.
- Editable install verified: `pip install --no-deps --no-build-isolation -e .` → `Successfully installed paws-ai-0.1.0`.
- Updated `.gitignore` (`**/node_modules/`, `src/*.egg-info/`) and `.github/workflows/ci.yml` (`mypy src/paws_ai`, `compileall -q src tests`).

## 7. Database / Analytics Layer Separation (Phase 6)
- Moved `build_daily_summary()` **verbatim** (zero calculation changes) from `storage/database.py` → `intelligence/summaries/builder.py`.
- Updated `storage/retention.py`, `monitoring/service.py`, and 9 test files.
- Verified `storage/database.py` now has **0** imports from `intelligence/` or `analytics/` (`A_STORAGE_CLEAN bad_imports=[]`).

## 8. Files Archived & Licensing Status
**5 historical documents archived via `git mv` into `docs/archive/`:**
1. `audit_report.md` → `docs/archive/audit_report.md`
2. `AUDIT_SUMMARY.md` → `docs/archive/AUDIT_SUMMARY.md`
3. `LIQUID_GLASS_REDESIGN_PLAN.md` → `docs/archive/LIQUID_GLASS_REDESIGN_PLAN.md`
4. `memory/audit-2026-12-17.md` → `docs/archive/audit-2026-12-17.md` (empty `memory/` removed)
5. `docs/phase4-architecture-audit.md` → `docs/archive/phase4-architecture-audit.md`

**Preserved untouched:** `assets/pet/cat.glb` + `LICENSE.txt` (CC0 1.0), `assets/monkey/monkey_idle.png` (still referenced by `tests/unit/test_pet_widget.py:63`), `assets/pet_candidates/` (incl. `production-backup/`), `docs/archive/pre-audit-2026-12-20/`.  
**Root `LICENSE`:** Intentionally NOT created — pending project-owner approval.

## 9. Validation Results (Exact Counts — Skips NOT Counted as Passes)

| Check | Exact Result |
|---|---|
| Module imports + cycle check | **59/59** imported, **0** cycles, `storage/database.py` **0** upward imports |
| Entry point (`paws-ai`) | `[('paws-ai', 'paws_ai.app.bootstrap:main')]`, `exe_exists=True` |
| Full offline Python suite (`pytest`) | **264 passed, 2 skipped, 0 failed** (17 subtests) in `144.98 s` (`260` baseline + `4` `test_paths.py`) |
| Live OCR `spawn` test (`test_ocr_live.py`) | **1 passed, 0 failed** in `94.26 s` (`cold=50.14 s`, `warm=35.71 s`, `conf=0.995`, **`max_qt_gap_ms=34.8`**, **`stalls_over_250ms=0`**) |
| Live Ollama summary (`test_ai_summary.py`) | **9 passed, 0 failed** in `38.99 s` |
| JS renderer tests (`node --test`) | **5 passed, 0 failed** in `316.7 ms` |
| App startup/shutdown (`paws_ai.app.bootstrap.main()`) | **`rc=0`** in `3,000.9 ms`, `db_exists=True` (offscreen + `QTWEBENGINE_DISABLE_SANDBOX=1`) |
| Wheel build & inspection (`paws_ai-0.1.0-py3-none-any.whl`) | **`923,028 B`**, `72` entries; **includes** `web/index.html`, `web/scene.bundle.js`, `assets/pet/cat.glb`, `assets/pet/LICENSE.txt`, `ocr/worker.py`, `core/paths.py`; **excludes** `pet_candidates`, `monkey_idle`, `node_modules`, `.sqlite3`, `audit_report` |
| Installed wheel resource resolution (isolated temp prefix outside repo) | **`INST_MODEL=True`**, **`INST_HTML=True`**, **`INST_BUNDLE=True`** |
| Existing live DB compatibility (`%LOCALAPPDATA%\PAWS AI\activity.sqlite3`) | `user_version=2`; `2026-12-10` `(6411.2, 6214.2, 197.8)`, `2026-12-17` `(494.8, 247.3, 236.4)`, `2026-12-18` `(1914.6, 1174.1, 670.0)`, `2026-12-20` `None`, rolling `3` / `0.707` / `data_science` |
| Ruff (`ruff check .`) | Deprecation warning eliminated; **`75`** style items (`35 E501`, `26 I001` import-sort from migration, `6 UP042`, `2 SIM102`, `2 SIM117`, `1 UP047`, `1 C401`, `1 F401`, `1 B905`) |

## 10. Remaining Technical Debt & Known Regressions
- **Known regressions:** **None.**
- **Remaining debt:**
  - `26` new `I001` import-order hints from automated path rewrite (mechanical `ruff check --fix --select I` during cleanup pass).
  - Pre-existing `dashboard/window.py` monolith (`2,822` lines) & `120+` MyPy errors.
  - Root `LICENSE` decision pending owner approval; `assets/monkey/monkey_idle.png` provenance unverified.
  - Hardcoded Ollama-only provider (`intelligence/providers/ollama.py`) — ready for Day 2 Part 3.
  - Stale `README.md`, `BUG_TRACKER.md`, `TEST_REPORT.md`.
