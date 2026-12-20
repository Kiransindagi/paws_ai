# Test Report

**Latest run:** 2026-12-20 (Python 3.12.10, PySide6 6.12.1, Windows)

Skipped tests are reported **separately** and are never counted as passed.

| Suite | Passed | Skipped | Failed | Notes |
| --- | ---: | ---: | ---: | --- |
| Full offline Python suite (`pytest -q -m "not requires_ollama" -p no:cacheprovider -o addopts="" --tb=short`) | **330** | **2** | **0** | `178.81 s` (+ `17` subtests passed). Skips: `LiveOllamaSummaryTests`, `LiveSubprocessPaddleOCRTests`. |
| DB v2 → v3 migration & paths (`test_db_migration_v2_to_v3.py`, `test_paths.py`) | **9** | **0** | **0** | `1.47 s` (prior run on unchanged code) |
| OCR worker integration (`test_ocr_worker.py`) | **11** | **0** | **0** | `29.57 s` (prior run on unchanged code) |
| Live Ollama summary integration (`test_ai_summary.py`) | **9** | **0** | **0** | `38.95 s` (real Ollama `0.33.3` loopback, prior run on unchanged code) |
| JavaScript renderer (`node --test src\paws_ai\pet\rendering\test\*.test.js`) | **5** | **0** | **0** | `243.58 ms` |
| Ruff (scoped Part 8 files) | **0 errors** | — | — | `All checks passed!` (no Python files changed in release gate) |
| Ruff (repo-wide `src tests --statistics`) | **55 errors** | — | — | Pre-existing (`21 E501`, `21 I001`, `6 UP042`, `2 SIM102`, `2 SIM117`, `1 UP047`, `1 F401`, `1 B905`) |
| MyPy (`dashboard`, `intelligence/memory`, `core/paths.py`) | **0 errors** | — | — | `Success: no issues found in 33 source files` |
| MyPy (repo-wide `src/paws_ai`) | **37 errors** | — | — | Across `17` of `91` source files |
| App startup/shutdown smoke test (`bootstrap.main()`) | **`rc=0`** | — | — | Offscreen 800 ms timer; `cat.glb` loaded; monitoring & semantic memory off (`worker_still_running` warning logged during short offscreen shutdown) |
| Wheel build & inspection (`paws_ai-0.1.0-py3-none-any.whl`) | **Verified** | — | — | `1,349,986` bytes, `110` entries; `License-Expression: Apache-2.0`; bundles `LICENSE`, `THIRD_PARTY_NOTICES.md`, `assets/pet/LICENSE.txt`, `cat.glb`, logo, `web/` |
| Active docs link & license check (`22` active `.md` files + `pyproject.toml`) | **Verified** | — | — | `0` broken links, `0` stale license statements |
| Live DB read-only integrity check | **Intact** | — | — | `90,112` bytes, `user_version=2`, `38` observations, `2` summaries, `2` jobs |
