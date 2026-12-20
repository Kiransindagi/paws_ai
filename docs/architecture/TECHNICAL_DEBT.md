# PAWS AI — Technical Debt Register

**Last updated:** 2026-12-20 (Day 1 / Part 4 validation)  
**Baseline:** `49bf40f` plus uncommitted Day 1 standardization + Part 2–4 fixes.

Prioritized strictly from directly verified measurements, compiler/linter output, and live database inspection.

---

## High Priority

| ID | Debt / Issue | Verified Evidence | Impact | Suggested Resolution (Day 2) |
|---|---|---|---|---|
| **TD-001** | Monolithic `DashboardWindow` & dual component libraries | `paws_ai/dashboard/window.py` is **2,822 lines** mixing inline Liquid Glass widgets (`GlassCard`, `StatCard`, `PulseRing`, `GlassSwitch`, `GlassAccordion`, `GlassChip`) with `components.py` (`PremiumCard`, `StatusIndicator`, `MetricCard`, `SectionHeader`, `ConnectionStatus`, `ActivityTimeline`, `InsightPanel`), duplicating design tokens and monkey-patching `.set_value` / `.animate_entrance`. Holds **63 of 120 MyPy errors**. | Slow UI iteration, fragile refactors, inconsistent visuals | Decompose into per-page view modules + single unified component/token library |
| **TD-002** | High `unknown` classification rate on real data | Live DB audit (`38` rows): **`23/38` (60.5%) `unknown`**. Breakdown: `WindowsTerminal.exe` `14` (9 idle w/ no OCR, 3 unchanged screen, 2 w/ OCR), `python.exe` `5` (all w/ OCR), `explorer.exe` `3` (all w/ OCR), `ChatGPT Classic.exe` `1`. Compounded by narrow rule tables and low free RAM (`0.78–2.90 GiB`) blocking `qwen3:8b`. | Under-reports productive time and weakens summaries | Expand contextual rule tables; evaluate `qwen3:0.6b` (~1.5 GiB requirement) as default lightweight classifier; skip unnecessary OCR on idle/shell noise |
| **TD-003** | Warm CPU OCR latency on full desktop frames | Live `1600×900 → 1280×720` PaddleOCR 3.8.0 benchmark: **cold `54.47 s`, warm `42.69 s`** (non-blocking for GUI after Part 2 subprocess isolation, max Qt stall `34.2 ms`). | High CPU usage; effective OCR throughput ~1.4 frames/min | Evaluate PaddleOCR mobile/tiny models, active-text ROI cropping, or optional ONNX/DirectML/CUDA acceleration |
| **TD-004** | Single hardcoded AI provider & env-var UX gap | `LocalAIProvider` (`intelligence/provider.py`) hardcodes `http://127.0.0.1:11434`. No `AIProvider` protocol/adapter layer exists. Settings dialogs read QSettings directly without showing when `PAWS_LOCAL_AI_ENABLED` / `PAWS_ACTIVITY_INSIGHTS_ENABLED` / `PAWS_LOCAL_AI_MODEL` overrides are active. | Blocks clean extensibility and confuses users debugging AI settings | Extract narrow `AIProvider` Protocol (Ollama default); surface effective source (`env` vs `saved`) in dialogs |

---

## Medium Priority

| ID | Debt / Issue | Verified Evidence | Impact | Suggested Resolution (Day 2) |
|---|---|---|---|---|
| **TD-005** | MyPy type errors across 20 source files | `mypy paws_ai` reports **120+ errors** (top files: `window.py` 63, `charts.py` 10, `renderer.py` 8, `settings_store.py` 6, `data.py` 5, `pet_preferences_store.py` 5, `pipeline.py` 4, `ocr.py` 4, `retention_settings.py` 4, `summary.py` 3). | Masks real type bugs (e.g., monkey-patched widget APIs) | Clear core/monitoring/intelligence/analytics first, then `dashboard/` during consolidation |
| **TD-006** | Repo-wide Ruff warnings & deprecated config | `ruff check .`: **45 errors** (`32 E501`, `6 UP042`, `2 SIM102`, `1 SIM117`, `1 UP047`, `1 C401`, `1 F401`, `1 B905`). `pyproject.toml` still uses deprecated top-level `select`/`ignore` instead of `[tool.ruff.lint]`. | CI lint job fails until cleaned up | Migrate `pyproject.toml` keys to `[tool.ruff.lint]`; fix mechanical style issues in dedicated cleanup PR |
| **TD-007** | Zero-duration first observation on start/resume | Live DB has **`3/38` rows with `duration_seconds = 0.0`** because `ActivityPipeline._last_poll_at` initializes as `None` on each monitoring enable/restart. | Slightly undercounts session start duration | Accept explicit initial poll delta or treat first sample as a marker/seed |
| **TD-008** | Uncommitted repository reorganization & release hygiene | Single commit `49bf40f` on `main` with large uncommitted changes (modified tracked files, deleted root tests replaced by `tests/unit|integration|e2e/`). Missing root `LICENSE` (though `pyproject.toml` says MIT). `assets/monkey/monkey_idle.png` has no license provenance. | Risk of losing work; blocks clean public release | Review and commit clean Day 1 baseline; add `LICENSE`; remove or document unverified monkey asset |
| **TD-009** | Missing `@pytest.mark.requires_ollama` marker | `.github/workflows/ci.yml` runs `pytest tests/ -m "not requires_ollama"`, but `LiveOllamaSummaryTests` lacks the marker (relies only on runtime `SkipTest`). | CI marker filtering does not isolate live Ollama tests cleanly | Add `@pytest.mark.requires_ollama` to `LiveOllamaSummaryTests` (and a `requires_ocr` marker to `LiveSubprocessPaddleOCRTests`) |
| **TD-010** | Unconditional DB initialization at startup | `app.py` calls `monitoring.start_background()` even with monitoring off, creating `activity.sqlite3` and running retention recovery immediately (`Q-001` in `docs/BUG_TRACKER.md`). | Minor privacy/expectation surprise before opt-in | Product decision: keep lazy-empty DB creation or defer until first opt-in |

---

## Low Priority

| ID | Debt / Issue | Verified Evidence | Impact | Suggested Resolution (Day 2) |
|---|---|---|---|---|
| **TD-011** | Overly broad OCR keyword suppression | `ocr.py` regex drops **all** OCR text in a frame on any single match (`pin`, `otp`, `password`, etc.). | Normal coding/docs screens containing those words lose OCR context | Redact only matching lines/credential values while still dropping obvious auth/login forms |
| **TD-012** | Headless / sandboxed WebEngine & tray constraints | `QWebEngineView` requires `QTWEBENGINE_DISABLE_SANDBOX=1` in restricted offscreen sandboxes; unavailable `QSystemTrayIcon` disables monitoring with only a warning. | Complicates automated headless E2E testing | Document env flag in `DEVELOPMENT_SETUP.md`; consider CLI diagnostic mode |
| **TD-013** | Consecutive duplicate window observations | Live DB has **`10/38` consecutive rows** with identical `(application, window_title)`. | Noisy raw timelines; redundant storage | Coalesce consecutive identical rows at read/rollup time (preserve exact durations) |
| **TD-014** | Stale `docs/BUG_TRACKER.md` & `docs/TEST_REPORT.md` | Both reflect 2026-12-16 before Day 1 verification and still reference old `unittest` paths. | Confusing onboarding docs | Archive or refresh during Day 2 release prep |

---

## Summary Counts (2026-12-20)

- **Python tests:** `260` total (exact post-fix results recorded in `DAY1_HANDOFF.md`)
- **JS renderer tests:** `5/5` passed (`224 ms`)
- **Ruff (repo-wide):** `45` errors (`32` line-length)
- **MyPy (`paws_ai`):** `120+` errors across `20` files (`63` in `dashboard/window.py`)
- **Live DB observations audited:** `38` rows (`23` unknown, `13` coding, `2` data_science, `9` idle, `26` screen_changed, `0` suppressed)
