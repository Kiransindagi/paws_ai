# Test Report

**Latest run:** 2026-12-20 (Python 3.12.10, PySide6 6.12.1, Windows)

Skipped tests are reported **separately** and are never counted as passed.

| Suite | Passed | Skipped | Failed | Notes |
| --- | ---: | ---: | ---: | --- |
| Full offline Python suite (`pytest -q -p no:cacheprovider -o addopts="" --tb=short`) | **330** | **2** | **0** | `179.78 s` (+ `17` subtests passed). Skips: `LiveOllamaSummaryTests`, `LiveSubprocessPaddleOCRTests`. |
| DB v2 → v3 migration & paths (`test_db_migration_v2_to_v3.py`, `test_paths.py`) | **9** | **0** | **0** | `1.47 s` |
| OCR worker integration (`test_ocr_worker.py`) | **11** | **0** | **0** | `29.57 s` |
| Live Ollama summary integration (`test_ai_summary.py`) | **9** | **0** | **0** | `38.95 s` (real Ollama `0.33.3` loopback) |
| JavaScript renderer (`node --test src\paws_ai\pet\rendering\test\*.test.js`) | **5** | **0** | **0** | `345 ms` |
| Ruff (scoped Part 8 files) | **0 errors** | — | — | `All checks passed!` |
| Ruff (repo-wide `src tests --statistics`) | **55 errors** | — | — | Pre-existing (`21 E501`, `21 I001`, `6 UP042`, `2 SIM102`, `2 SIM117`, `1 UP047`, `1 F401`, `1 B905`) |
| MyPy (`dashboard`, `intelligence/memory`, `core/paths.py`) | **0 errors** | — | — | `Success: no issues found in 33 source files` |
| MyPy (repo-wide `src/paws_ai`) | **37 errors** | — | — | Across `17` of `91` source files |
| App startup/shutdown smoke test (`bootstrap.main()`) | **`rc=0`** | — | — | `2,790.9 ms`, monitoring & semantic memory off by default |
| Wheel build & inspection (`paws_ai-0.1.0-py3-none-any.whl`) | **Verified** | — | — | `1,341,345` bytes, `107` entries |
| Public docs link & milestone check (`16` public files) | **Verified** | — | — | `0` broken links, `0` milestone leaks |
| Live DB read-only integrity check | **Intact** | — | — | `user_version=2`, `38` observations, `2` summaries, `2` jobs |
