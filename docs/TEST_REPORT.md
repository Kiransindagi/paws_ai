# Test Report

**Latest run:** 2026-12-20 — `v0.2.0.dev0` (Python 3.12.10, PySide6 6.12.1, Windows)

Skipped tests are reported **separately** and are never counted as passed.

## v0.2.0.dev0 Verification Summary

| Suite | Passed | Skipped | Failed | Notes |
| --- | ---: | ---: | ---: | --- |
| Full offline Python suite (`pytest -q -m "not requires_ollama" -p no:cacheprovider`) | **372** | **2** | **0** | `169.21 s`. Skips: `LiveOllamaSummaryTests` (offline marker), `LiveSubprocessPaddleOCRTests`. Earlier run had 1 midnight-rollover test anchor bug in `test_analytics_over_multiple_days` (fixed to anchor `base` at local `08:00`). |
| Live Ollama summary integration (`tests/integration/test_ai_summary.py`) | **9** | **0** | **0** | `5.37 s` on real Ollama `0.33.3` with `qwen3:0.6b`. Fixed truncated JSON (`max_output_tokens=640` in `builder.py`) and resource-safe model preference order (`qwen3:0.6b` before `qwen3:8b`). |
| Isolated live Ollama (`qwen3:0.6b`) end-to-end smoke test | **Pass** | **0** | **0** | `5.03 s` latency on temp SQLite v4 DB (zero writes to live DB/QSettings): `strip_thinking_blocks` + JSON parse → SQLite v4 → `LearningTracker` (`1200.0 s` passive) → deterministic `CoachReport` → `hybrid_ai` `enhance_coach_with_ai`. |
| New v0.2.0 targeted suites (`test_context_classification.py`, `test_learning_tracker.py`, `test_ai_coach.py`, `test_provider_reliability.py`, `test_dashboard_v2.py`) | **39** | **0** | **0** | `12` context + `7` learning + `8` coach + `8` provider reliability + `4` dashboard v2. |
| JavaScript renderer (`npm --prefix src\paws_ai\pet\rendering test`) | **5** | **0** | **0** | `268.70 ms` |
| Ruff (`ruff check .` & `ruff format --check .`) | **0 errors** | — | — | `All checks passed!`; `168 files already formatted`. |
| MyPy (`mypy src/paws_ai`) | **0 errors** | — | — | `Success: no issues found in 98 source files`. |
| Wheel build & inspection (`paws_ai-0.2.0.dev0-py3-none-any.whl`) | **Verified** | — | — | `1,377,394` bytes, `116` entries; `Version: 0.2.0.dev0`, `License-Expression: Apache-2.0`; includes `learning/`, `coaching.py`, `pages/learning.py`; zero `.sqlite3`/`.env`/`pet_candidates`. |
| Safety checks (`v0.1.0` tag & live DB) | **Intact** | — | — | `v0.1.0^{commit}` == `e272119c428f75c8b2deae4dd9f6f5bff9f830fe`; live `%LOCALAPPDATA%\PAWS AI\activity.sqlite3` intact (`135,168` bytes). |

## v0.1.0 Baseline (Historical)

| Suite | Passed | Skipped | Failed | Notes |
| --- | ---: | ---: | ---: | --- |
| Full offline Python suite (`pytest -q -m "not requires_ollama" -p no:cacheprovider -o addopts="" --tb=short`) | **332** | **2** | **1 → 0** | Initial run `186.95 s` (+ `17` subtests) had 1 `MagicMock` regression in `test_pipeline_creates_raw_observations`; fixed in `pipeline.py`/`processor.py` and re-verified (`32 passed, 0 failed` in `116.92 s` on `test_analytics_integration.py` + `test_ocr_worker.py`). Skips: `LiveOllamaSummaryTests`, `LiveSubprocessPaddleOCRTests`. |
| DB v2 → v3 migration & paths (`test_db_migration_v2_to_v3.py`, `test_paths.py`) | **9** | **0** | **0** | `1.47 s` (prior run on unchanged code) |
| Live Ollama summary integration (`test_ai_summary.py`) | **9** | **0** | **0** | Included in combined live+OCR run (`21 passed in 163.48 s`, real Ollama `0.33.3`) |
| OCR worker integration (`test_ocr_worker.py`) | **11** | **0** | **0** | Re-verified post-fix (`32 passed` combined with `test_analytics_integration.py`) |
| Live PaddleOCR subprocess responsiveness (`test_ocr_live.py`) | **1** | **0** | **0** | Included in combined live+OCR run (`21 passed in 163.48 s`) |
| JavaScript renderer (`node --test src\paws_ai\pet\rendering\test\*.test.js`) | **5** | **0** | **0** | `782.31 ms` |
| Ruff (repo-wide `src tests`) | **0 errors** | — | — | `All checks passed!` (reduced from `55` errors) |
| MyPy (repo-wide `src/paws_ai`) | **0 errors** | — | — | `Success: no issues found in 91 source files` (reduced from `37` errors) |
| App startup/shutdown smoke test (`bootstrap.main()`, temp DB) | **`rc=0`** | — | — | Offscreen 800 ms timer; `WORKER_STILL_RUNNING_COUNT: 0` (clean shutdown verified) |
| Wheel build & isolated venv install (`paws_ai-0.1.0-py3-none-any.whl`) | **Verified** | — | — | `1,351,203` bytes (`SHA-256 ae6e70b7...`), `110` entries; `License-Expression: Apache-2.0`; isolated venv install & `paws-ai.exe` + all resource paths verified |
| Active docs link & license check (`22` active `.md` files + `pyproject.toml`) | **Verified** | — | — | `0` broken links, `0` stale license statements |
| Live DB read-only integrity check | **Intact** | — | — | `135,168` bytes, `user_version=3` (migrated by owner manual launch), `31` observations, `3` summaries, `0` memory embeddings, `3` jobs |
