# Test Report

**Latest run:** 2026-12-20 (Python 3.12.10, PySide6 6.12.1, Windows)

Skipped tests are reported **separately** and are never counted as passed.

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
