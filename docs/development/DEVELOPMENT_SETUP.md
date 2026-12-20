# PAWS AI — Development Setup

**Version:** 2026-12-19
**Platform:** Windows 10/11 (primary), Linux/macOS (partial — monitoring is Windows-only)

---

## Prerequisites

### Required
- **Python 3.12+** — [python.org](https://www.python.org/downloads/windows/)
- **Git** — [git-scm.com](https://git-scm.com/download/win)
- **Ollama** (for local AI features) — [ollama.com](https://ollama.com/download/windows)

### Recommended
- **Node.js 20+** — [nodejs.org](https://nodejs.org/) (for renderer rebuilds)
- **Visual Studio Build Tools** — [visualstudio.microsoft.com](https://visualstudio.microsoft.com/downloads/#build-tools-for-visual-studio-2022) (for native extensions)

---

## Quick Start

```powershell
# 1. Clone and enter repository
git clone <repository-url>
cd "E:\projects\PAWS AI"

# 2. Create virtual environment
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1

# 3. Install core dependencies
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

# 4. Install monitoring dependencies (optional, required for capture/OCR)
python -m pip install -r requirements-monitoring.txt

# 5. Configure environment (optional)
Copy-Item .env.example .env
# Edit .env with your preferences

# 6. Run tests to verify setup
$env:QT_QPA_PLATFORM = "offscreen"
python -m pytest tests/unit tests/integration -v --tb=short
Remove-Item Env:QT_QPA_PLATFORM

# 7. Run application
python -m paws_ai
```

---

## Environment Configuration

### `.env.example` (copy to `.env` and customize)

```bash
# Monitoring (opt-in, off by default)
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

# Privacy (extends built-in lists)
PAWS_EXCLUDED_PROCESSES=
PAWS_SENSITIVE_TITLE_TERMS=

# Local AI (opt-in, off by default)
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

### Key Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `PAWS_MONITORING_ENABLED` | `0` | Start monitoring automatically (`1`/`true`/`yes`/`on`) |
| `PAWS_LOCAL_AI_ENABLED` | `0` | Enable Ollama inference (`1`/`true`/`yes`/`on`) |
| `PAWS_LOCAL_AI_MODEL` | `qwen3:8b` | Ollama model name for summaries |
| `PAWS_ACTIVITY_DATABASE` | `%LOCALAPPDATA%\PAWS AI\activity.sqlite3` | SQLite database path |

**Never commit `.env`** — it's in `.gitignore`. Real credentials stay outside Git.

---

## Ollama Setup (Local AI)

```powershell
# 1. Install Ollama from https://ollama.com/download/windows
# 2. Start Ollama service (runs on 127.0.0.1:11434)
ollama serve

# 3. Pull recommended models
ollama pull qwen3:0.6b    # Pipeline classification (small, fast)
ollama pull qwen3:8b      # Daily summaries (default)
ollama pull gemma4:latest # Alternative

# 4. Verify
ollama list
curl http://127.0.0.1:11434/api/tags
```

**Memory requirements:** `qwen3:8b` needs ~6.2 GB available RAM (model + 1 GB reserve). The app checks this before inference.

---

## Running Tests

### Test Categories

```powershell
# Unit tests (fast, no external deps)
$env:QT_QPA_PLATFORM = "offscreen"
python -m pytest tests/unit -v
Remove-Item Env:QT_QPA_PLATFORM

# Integration tests (SQLite, mocked Ollama)
$env:QT_QPA_PLATFORM = "offscreen"
python -m pytest tests/integration -v -m "not ollama"
Remove-Item Env:QT_QPA_PLATFORM

# E2E tests (full stack, mocked Ollama)
$env:QT_QPA_PLATFORM = "offscreen"
python -m pytest tests/e2e -v -m "not ollama"
Remove-Item Env:QT_QPA_PLATFORM

# Live Ollama tests (requires running Ollama)
python -m pytest -m ollama -v

# All offline tests (CI default)
$env:QT_QPA_PLATFORM = "offscreen"
python -m pytest tests/unit tests/integration tests/e2e -m "not ollama" -v
Remove-Item Env:QT_QPA_PLATFORM
```

### Test Markers

| Marker | Description | Requires |
|--------|-------------|----------|
| `unit` | Pure unit tests, fully mocked | Nothing |
| `integration` | Component integration, mocked Ollama | SQLite |
| `e2e` | End-to-end flows, mocked Ollama | Full stack |
| `ollama` | Tests that hit real Ollama API | Running Ollama @ 11434 |
| `slow` | Tests taking >5s | Varies |
| `windows` | Windows-only functionality | Windows OS |

---

## Code Quality Checks

```powershell
# Syntax check
python -m compileall -q paws_ai tests

# Linting (Ruff)
python -m ruff check paws_ai tests

# Formatting check (Ruff)
python -m ruff format --check paws_ai tests

# Type checking (MyPy)
python -m mypy paws_ai

# Dependency vulnerability scan
python -m pip install pip-audit
python -m pip-audit

# Dependency consistency
python -m pip check
```

### Pre-commit (optional)

```powershell
python -m pip install pre-commit
pre-commit install
pre-commit run --all-files
```

---

## Renderer Development (Three.js)

```powershell
cd paws_ai/rendering

# Install Node dependencies
npm ci

# Run renderer tests
npm test

# Development server (hot reload)
npm run dev

# Production build (outputs to paws_ai/rendering/dist)
npm run build
```

**The checked-in `dist/` bundle runs without Node.js.** Only rebuild after editing renderer source.

---

## Application Entry Points

```powershell
# Main application
python -m paws_ai

# Dashboard only (for UI development)
python -m paws_ai.dashboard.window

# Settings dialog only
python -m paws_ai.intelligence.settings_dialog

# Tray only
python -m paws_ai.tray
```

---

## Debugging

### Logging

```powershell
# Enable debug logging
$env:PAWS_LOG_LEVEL = "DEBUG"
python -m paws_ai

# Log file location
%LOCALAPPDATA%\PAWS AI\logs\paws_ai.log
```

### Common Issues

| Issue | Solution |
|-------|----------|
| `ModuleNotFoundError: PySide6` | Run from `.venv`: `.\.venv\Scripts\Activate.ps1` |
| `ModuleNotFoundError: pywin32` | `python -m pip install pywin32` then `python -m pip install pywin32_postinstall` |
| `QT_QPA_PLATFORM` errors | Set `$env:QT_QPA_PLATFORM = "offscreen"` for headless tests |
| Ollama connection refused | `ollama serve` in separate terminal |
| OCR model download fails | Check internet; PaddleOCR downloads on first run |
| Tests hang on Windows | Use `offscreen` platform; some Qt tests need display |

---

## Project Structure

```
E:\projects\PAWS AI\
├── .github/workflows/ci.yml          # CI pipeline
├── .env.example                      # Environment template
├── pyproject.toml                    # Project config (ruff, mypy, pytest, coverage)
├── requirements.txt                  # Core dependencies
├── requirements-monitoring.txt       # Monitoring extras
├── README.md                         # User-facing docs
├── CHANGELOG.md                      # Version history
├── CONTRIBUTING.md                   # Contribution guide
├── SECURITY.md                       # Security policy
├── PROJECT_STATUS.md                 # Authoritative project status
├── docs/
│   ├── architecture/
│   │   ├── REPOSITORY_AUDIT.md       # Codebase audit
│   │   └── SYSTEM_ARCHITECTURE.md    # This document's parent
│   ├── development/
│   │   ├── DEVELOPMENT_SETUP.md      # This file
│   │   └── TEST_STRATEGY.md          # Test organization
│   └── privacy/
│       └── PRIVACY_MODEL.md          # Privacy architecture
├── paws_ai/
│   ├── app.py                        # Entry point
│   ├── config.py                     # Settings
│   ├── tray.py                       # System tray
│   ├── hotkeys.py                    # Global hotkeys
│   ├── settings_dialog.py            # Pet/AI settings UI
│   ├── monitoring/                   # Capture, OCR, pipeline, storage
│   ├── intelligence/                 # Classification, AI, analysis
│   ├── dashboard/                    # Analytics UI (Liquid Glass)
│   ├── analytics/                    # Analytics engine
│   ├── pet/                          # 3D pet widget, behavior, renderer
│   ├── platform/                     # Windows APIs
│   └── utils/                        # Logging, helpers
├── tests/
│   ├── unit/                         # Pure unit tests
│   ├── integration/                  # Component integration
│   ├── e2e/                          # End-to-end flows
│   ├── performance/                  # Performance benchmarks
│   ├── security/                     # Security tests
│   └── fixtures/                     # Test assets
├── assets/
│   ├── pet/cat.glb                   # Production Vuena cat (CC0)
│   └── monkey/                       # Reference assets (not shipped)
├── data/                             # Runtime data (gitignored)
├── logs/                             # Rotating logs (gitignored)
└── .venv/                            # Virtual environment (gitignored)
```

---

## CI/CD Pipeline (GitHub Actions)

The `.github/workflows/ci.yml` runs on every push/PR:

1. **lint-and-typecheck** — Ruff lint, Ruff format, MyPy type check
2. **offline-tests** — Unit + integration tests (no Ollama)
3. **dependency-check** — pip-audit vulnerability scan
4. **build-validation** — Syntax check, `pip check`, package build
5. **e2e-tests** — (optional, disabled by default) Full E2E with Ollama

```yaml
# Trigger e2e tests manually:
# gh workflow run ci.yml -f run_e2e=true
```

---

## Useful Commands Reference

```powershell
# Full offline test suite (what CI runs)
$env:QT_QPA_PLATFORM = "offscreen"
python -m pytest tests/unit tests/integration tests/e2e -m "not ollama" -x --tb=short
Remove-Item Env:QT_QPA_PLATFORM

# Single test file
$env:QT_QPA_PLATFORM = "offscreen"
python -m pytest tests/unit/test_behavior.py -v
Remove-Item Env:QT_QPA_PLATFORM

# Test with coverage
$env:QT_QPA_PLATFORM = "offscreen"
python -m pytest tests/unit tests/integration --cov=paws_ai --cov-report=term-missing
Remove-Item Env:QT_QPA_PLATFORM

# Run specific marker
python -m pytest -m "unit and not slow" -v

# Update dependencies
python -m pip install --upgrade -r requirements.txt
python -m pip install --upgrade -r requirements-monitoring.txt
python -m pip check
```

---

## Troubleshooting Checklist

- [ ] Virtual environment activated (`(.venv)` in prompt)
- [ ] Python 3.12+ (`python --version`)
- [ ] Dependencies installed (`pip list | grep -E "PySide6|paddle|mss|ollama"`)
- [ ] Ollama running (`curl http://127.0.0.1:11434/api/tags`) — for AI features
- [ ] `QT_QPA_PLATFORM=offscreen` for headless tests
- [ ] No conflicting global packages (use venv)
- [ ] Windows 10/11 for monitoring features
- [ ] `.env` configured if customizing defaults

---

## Next Steps

1. Read [SYSTEM_ARCHITECTURE.md](../architecture/SYSTEM_ARCHITECTURE.md) for module details
2. Read [TEST_STRATEGY.md](TEST_STRATEGY.md) for test organization
3. Read [PRIVACY_MODEL.md](../../privacy/PRIVACY_MODEL.md) for privacy architecture
4. Run tests to verify setup
5. Start developing!

---

## Support

- **Issues:** GitHub Issues (include steps, logs, environment)
- **Security:** Private GitHub Security Advisory
- **Architecture questions:** See [REPOSITORY_AUDIT.md](../architecture/REPOSITORY_AUDIT.md)