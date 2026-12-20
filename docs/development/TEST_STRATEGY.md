# Test Strategy — PAWS AI

**Status:** Implemented and validated (232 tests passing)

---

## Test Categories

| Category | Directory | Description | Execution |
|---|---|---|---|
| **Unit** | `tests/unit/` | Fast, isolated tests with no external dependencies. Test individual functions, classes, and dataclasses. Mock all I/O. | `pytest tests/unit/` |
| **Integration** | `tests/integration/` | Tests that exercise multiple components together. May use SQLite, mocked Ollama, mocked screen capture. No network required. | `pytest tests/integration/` |
| **End-to-End** | `tests/e2e/` | Full pipeline tests requiring real Ollama instance. Validate complete workflows from capture → OCR → AI → storage → summary. | `pytest tests/e2e/` (requires Ollama) |
| **Performance** | `tests/performance/` | Benchmarks and load tests. Not yet implemented. | `pytest tests/performance/` |
| **Security** | `tests/security/` | Security-focused tests (input validation, privacy boundaries). Not yet implemented. | `pytest tests/security/` |

---

## Test Markers

Use `-m` to select subsets:

```bash
# Fast offline tests only (default CI)
pytest tests/ -m "not requires_ollama"

# Only tests requiring Ollama
pytest tests/ -m "requires_ollama"

# Unit tests only
pytest tests/unit/

# Integration tests only
pytest tests/integration/

# E2E tests only (requires Ollama)
pytest tests/e2e/
```

---

## Offline vs Online Tests

### Offline (Run in Every CI)
- All unit tests (`tests/unit/`)
- All integration tests (`tests/integration/`) — use mocked providers
- **No Ollama required**
- **No network access required**
- **No GPU/GPU drivers required**
- Expected time: ~60 seconds

### Online (Optional / Manual)
- E2E tests (`tests/e2e/`) — require running Ollama at `http://127.0.0.1:11434`
- Marked with `@pytest.mark.requires_ollama`
- Run locally or in dedicated CI job with Ollama installed
- Expected time: ~30 seconds additional

---

## Running Tests

### Local Development
```bash
# Install dev dependencies
pip install -e ".[dev]"

# Run all offline tests (fast, default)
pytest tests/ -m "not requires_ollama"

# Run all tests including Ollama (requires Ollama running)
pytest tests/

# Run specific category
pytest tests/unit/
pytest tests/integration/
pytest tests/e2e/
```

### CI Pipeline (GitHub Actions)
The `.github/workflows/ci.yml` runs:
1. Python syntax validation (`python -m compileall`)
2. Ruff linting (`ruff check .`)
3. Ruff format check (`ruff format --check .`)
4. Type checking (`mypy paws_ai`)
5. **Offline unit + integration tests** (`pytest tests/ -m "not requires_ollama"`)
6. Dependency vulnerability check (`pip-audit` or similar)

**Ollama is NOT required in CI.** E2E tests are excluded from standard CI.

---

## Test Inventory

| Module | Category | Tests | Ollama Required | Notes |
|---|---|---|---|---|
| `test_config.py` | Unit | 5 | No | Settings parsing, validation |
| `test_hotkeys.py` | Unit | 4 | No | Global hotkey registration |
| `test_behavior.py` | Unit | 12 | No | Pet behavior controller |
| `test_pet_preferences.py` | Unit | 5 | No | Preferences dataclasses |
| `test_pet_widget.py` | Unit | 18 | No | Pet window, renderer integration |
| `test_renderer.py` | Unit | 5 | No | Three.js bundle, GLB validation |
| `test_retention_settings.py` | Unit | 12 | No | Retention config validation |
| `test_analytics.py` | Integration | 17 | No | Deterministic calculations |
| `test_analytics_integration.py` | Integration | 4 | No | AnalyticsEngine + DB |
| `test_monitoring.py` | Integration | 28 | No | Pipeline, OCR, scheduler (mocked) |
| `test_monitoring_ui.py` | Integration | 7 | No | Controller + tray + Qt |
| `test_intelligence.py` | Integration | 14 | **Yes (marked)** | Intelligence service, mocked + live |
| `test_activity_store.py` | Integration | 11 | No | SQLite CRUD, retention |
| `test_dashboard_data.py` | Integration | 8 | No | DashboardSnapshot assembly |
| `test_dashboard_window.py` | Integration | 12 | No | Dashboard UI, offscreen Qt |
| `test_dashboard_phase1.py` | Integration | 3 | No | Dashboard phase 1 features |
| `test_ai_summary.py` | Integration | 5 | **Yes (marked)** | Summary generator, mocked + live |
| `test_memory_delete.py` | Integration | 2 | No | Day deletion |
| `test_retention_e2e.py` | E2E | 4 | **Yes** | Full retention pipeline |

**Total:** 232 tests (17 subtests)

---

## Coverage Policy

| Area | Target | Status |
|---|---|---|
| Core logic (config, analytics, models) | 90%+ | ✅ Covered |
| Monitoring pipeline (capture, OCR, scheduler) | 80%+ | ✅ Covered |
| Intelligence service (queue, cache, provider) | 80%+ | ✅ Covered |
| Dashboard data assembly | 70%+ | ✅ Covered |
| Database operations | 90%+ | ✅ Covered |
| Retention/summary lifecycle | 90%+ | ✅ Covered |
| UI components (offscreen Qt) | 60%+ | ✅ Covered |
| Pet behavior/renderer | 60%+ | ✅ Covered |

Run coverage:
```bash
pytest tests/ -m "not requires_ollama" --cov=paws_ai --cov-report=term-missing
```

---

## Adding New Tests

### Unit Test Template
```python
# tests/unit/test_<module>.py
import unittest
from unittest.mock import Mock, patch

from paws_ai.<module> import <ClassUnderTest>

class Test<ClassUnderTest>(unittest.TestCase):
    def test_<behavior>_<expected_result>(self) -> None:
        # Arrange
        # Act
        # Assert
```

### Integration Test Template
```python
# tests/integration/test_<feature>.py
import tempfile
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from paws_ai.<module> import <ClassUnderTest>

class Test<Feature>Integration(unittest.TestCase):
    def test_<workflow>_<expected_result>(self) -> None:
        # Use real SQLite, mocked external services
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.sqlite3"
            # ...
```

### E2E Test Template
```python
# tests/e2e/test_<workflow>.py
import pytest
from unittest.mock import patch

from paws_ai.<module> import <ClassUnderTest>

@pytest.mark.requires_ollama
class Test<Workflow>E2E(unittest.TestCase):
    def test_<full_pipeline>_<expected_result>(self) -> None:
        # Requires real Ollama at 127.0.0.1:11434
```

---

## Test Quality Rules

1. **No test deletion without written justification** — Only remove tests that are demonstrably duplicated or test deleted code.
2. **No silent failures** — Every test must assert something meaningful.
3. **No machine-specific paths** — Use `Path(__file__).resolve().parents[n]` to reach project root.
4. **No external service dependencies in offline tests** — Ollama, network, GPU must be mocked or marked.
5. **Fast unit tests** — Unit tests must complete in <1 second each.
6. **Deterministic integration tests** — No flaky timing dependencies; use mocks for time.
7. **Clear test names** — Format: `test_<behavior>_<expected_result>()`.

---

## CI Commands Reference

```bash
# Syntax + lint + format + types + offline tests
python -m compileall paws_ai tests
ruff check .
ruff format --check .
mypy paws_ai
pytest tests/ -m "not requires_ollama" -v --tb=short

# Full local validation (with Ollama)
pytest tests/ -v --tb=short

# Quick smoke test
pytest tests/unit/ -q
```

---

## Troubleshooting

| Issue | Resolution |
|---|---|
| `ModuleNotFoundError: pytest` | `pip install pytest pytest-qt` |
| `ModuleNotFoundError: PySide6` | `pip install -e .` or `pip install -r requirements.txt` |
| Ollama tests fail | Start Ollama: `ollama serve` and ensure `qwen3:0.6b` is pulled |
| Asset path failures in tests | Tests use `Path(__file__).resolve().parents[2]` for project root |
| Qt offscreen failures | Set `QT_QPA_PLATFORM=offscreen` (handled by pytest-qt) |