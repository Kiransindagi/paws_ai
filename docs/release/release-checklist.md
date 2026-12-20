# Release Readiness Checklist

Honest pre-release evaluation for PAWS AI (`v0.1.0`). Automated tests passing alone does **not** imply production readiness.

Status key: **Verified** | **Needs work** | **Blocked** | **Not applicable**

## 1. Application Quality

| Item | Status | Notes |
| --- | --- | --- |
| Clean application startup & shutdown | **Verified** | `bootstrap.main()` exits `rc=0`, monitoring & semantic memory off by default, clean worker shutdown |
| Monitoring enable/disable & tray gating | **Verified** | Opt-in confirmation, refuses start without visible tray, bounded background loop |
| OCR subprocess lifecycle (`spawn`) | **Verified** | Bounded queues (`max=2`), PNG IPC, timeout/crash recovery, parent watchdog, zero GUI stalls |
| Warm CPU OCR latency | **Needs work** | Non-blocking in subprocess, but ~42.7 s warm on `1280×720` CPU frames; mobile/ROI/GPU tuning remains future work |
| Dashboard functionality & responsiveness | **Verified** | Async `QThreadPool` reads, `500 ms` throttle, 6 pages, responsive `1440×900` / `1280×800` / `1024×680`, Light/Dark themes |
| Official logo in dashboard & window icon | **Verified** | `branding_logo_path()` used in nav rail, About card, and window icon; visually verified in screenshots |
| 3D desktop pet (`cat.glb`, CC0) | **Verified** | Frameless translucent always-on-top window, drag/roam/animation controller, 20 Python + 5 JS tests passing |
| AI provider configuration & fallback | **Verified** | Ollama, LM Studio, llama.cpp, OpenAI, NVIDIA NIM, Gemini, custom endpoints; rules-only works without any LLM |
| Rule-based classification coverage | **Needs work** | Historical live DB still shows elevated `unknown` share on generic terminal/script windows |
| Semantic memory (opt-in) | **Verified** | Schema v3, hybrid retrieval, keyword fallback, non-blocking worker, delete/clear controls, 18 tests passing |
| Data retention & deletion cascades | **Verified** | 24 h detail / 40 d summary & memory policy, transactional cascade in `delete_day()`, `delete_all_data()`, `delete_expired_summaries()` |
| Database v2 → v3 migration | **Verified** | Tested on disposable copies (row preservation, 4 indexes, idempotency, interrupted-migration recovery, backup/restore, rollback) |
| Offline automated test suite | **Verified** | Exact counts recorded in `docs/TEST_REPORT.md` |

## 2. Security & Privacy

| Item | Status | Notes |
| --- | --- | --- |
| Credential storage (Windows Credential Manager) | **Verified** | Win32 DPAPI store, never in SQLite or `QSettings`, never echoed in UI/logs |
| Secret leakage checks | **Verified** | No real keys committed; `.env` gitignored; `.env.example` placeholders only |
| Cloud consent & local-only enforcement | **Verified** | Enforced inside `AIProviderManager` before any outbound call; no silent local-to-cloud fallback |
| OCR & pre-capture privacy filtering | **Verified** | Best-effort exclusions & sensitive regex suppression; limitations documented honestly in `privacy.md` |
| SQLite encryption at rest | **Needs work** | Detailed OCR text (up to 24 h) is unencrypted on disk; recommend BitLocker until encrypted storage is evaluated |
| Dependency vulnerability scan (`pip-audit`) | **Needs work** | Configured in `.github/workflows/ci.yml` but not yet executed in CI |
| Startup database creation decision (`Q-001`) | **Needs work** | App creates empty `activity.sqlite3` at launch even before monitoring opt-in; confirm desired UX |

## 3. Packaging & Code Quality

| Item | Status | Notes |
| --- | --- | --- |
| Wheel contents & required assets | **Verified** | Verified wheel has `License-Expression: Apache-2.0`, bundles `LICENSE`, `THIRD_PARTY_NOTICES.md`, `web/`, `cat.glb`, `LICENSE.txt`, and `branding/paws-ai-logo.png`, excludes `pet_candidates`/`node_modules` |
| `paws-ai` GUI entry point & `pyproject.toml` URLs | **Verified** | Points to `paws_ai.app.bootstrap:main` and `https://github.com/Kiransindagi/paws_ai` |
| Version metadata (`0.1.0`) | **Verified** | Consistent across `pyproject.toml` and About card |
| Windows compatibility | **Verified** | Primary target platform (Python 3.12+) |
| macOS / Linux support | **Not applicable** | Windows-only APIs used for monitoring, idle, and DPAPI credentials |
| Repo-wide Ruff lint & format | **Needs work** | Modified modules pass cleanly; pre-existing repo-wide Ruff warnings remain (see `TEST_REPORT.md`) |
| Repo-wide MyPy type check | **Needs work** | `dashboard/` and `intelligence/memory/` pass with 0 errors; pre-existing errors remain in older modules |

## 4. User Experience

| Item | Status | Notes |
| --- | --- | --- |
| First-launch flow & empty states | **Verified** | Never fabricates `0%` scores or fake insights; clear empty messages |
| Monitoring opt-in explanation | **Verified** | Confirmation dialog & persistent status indicators in rail, header, and Privacy page |
| Error messages & diagnostics accordion | **Verified** | Human-readable AI status & collapsed technical diagnostics on Privacy page |
| Data deletion confirmation | **Verified** | Confirmed single-day, single-memory, clear-all-memories, and delete-all-data flows |

## 5. GitHub & Open-Source Readiness

| Item | Status | Notes |
| --- | --- | --- |
| `README.md` with official logo & real screenshots | **Verified** | Uses `assets/branding/paws-ai-logo.png` and `docs/screenshots/*.png` |
| Clean public documentation under `docs/` | **Verified** | Consolidated engineering history lives in `docs/development/DEVELOPMENT_LIFECYCLE.md` |
| `.gitignore` & `.env.example` | **Verified** | Excludes secrets, DBs, caches, venvs, build artifacts |
| `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md` | **Verified** | Updated paths, commands, and security scope |
| Issue & PR templates | **Verified** | `.github/ISSUE_TEMPLATE/` and `.github/PULL_REQUEST_TEMPLATE.md` present |
| GitHub Actions CI run | **Needs work** | Workflow updated locally; has not yet executed on GitHub Actions |
| **Root project `LICENSE` decision** | **Verified** | Apache License 2.0 in root `LICENSE` (`Copyright 2026 Kiran Sindagi`), PEP 639 `license = "Apache-2.0"` in `pyproject.toml`, and `THIRD_PARTY_NOTICES.md` bundled in wheel |
| Third-party asset provenance | **Needs work** | Bundled assets cleared (`cat.glb` CC0 1.0, Three.js MIT notice in `THIRD_PARTY_NOTICES.md`, `paws-ai-logo.png` owner branding); `assets/pet_candidates/gobkit-vol6/Proboscismonkey.glb` & `2` `.zip` archives remain unreviewed backups (excluded from wheel) |
| Tagged public release & GitHub push | **Blocked** | Root `LICENSE` resolved; pending owner decision on candidate archives in public Git history and manual reconciliation/push to `https://github.com/Kiransindagi/paws_ai` |
