# Contributing to PAWS AI

Thanks for helping improve PAWS AI. Please read [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) and [SECURITY.md](SECURITY.md) first.

## Ground Rules

- **Privacy is non-negotiable.** Monitoring, AI inference, and semantic memory stay opt-in and disabled by default. Never send screenshots, raw OCR text from suppressed frames, or excluded-window data externally. All cloud calls must pass through `AIProviderManager` with local-only mode disabled and explicit user consent granted.
- **Never commit secrets** (`.env`, API keys, DPAPI credentials) or user databases (`*.sqlite3`).
- **Preserve backward compatibility** for SQLite migrations and settings stores, and add regression tests for every bug fix.

## Development Setup

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[monitoring,dev]"
```

See [docs/development/setup.md](docs/development/setup.md) for full details.

## Running Checks Before Opening a PR

```powershell
# Offline Python tests
$env:QT_QPA_PLATFORM = "offscreen"
pytest -q -m "not requires_ollama"
Remove-Item Env:QT_QPA_PLATFORM

# JavaScript renderer tests (requires Node.js)
node --test src\paws_ai\pet\rendering\test\*.test.js

# Linting & type checking
ruff check src tests
mypy src/paws_ai
```

Automated tests must never capture the real desktop or require real cloud API keys.

## Common Extension Points

- **AI providers:** implement `AIProvider` in `src/paws_ai/intelligence/providers/base.py` (or reuse `openai_compat.py`) and register in `registry.py`.
- **Activity taxonomy & rules:** `src/paws_ai/core/taxonomy.py` and `src/paws_ai/intelligence/classification/`.
- **Semantic memory:** `src/paws_ai/intelligence/memory/`.
- **Monitoring & OCR:** `src/paws_ai/monitoring/capture/`, `monitoring/ocr/`, and `monitoring/privacy/`.
- **Dashboard:** `src/paws_ai/dashboard/{components,pages,themes}/`.
- **Pet behaviors & animations:** `src/paws_ai/pet/behavior.py` and `src/paws_ai/pet/rendering/web/animation_controller.js`.

## Pull Request Expectations

1. Open an issue first for large architectural changes.
2. Keep changes focused and small.
3. Update relevant documentation under `docs/` when changing user-facing behavior or configuration.
4. Report exact test results (passed, skipped, failed separately) in the PR description.

## Licensing of Contributions

PAWS AI is licensed under the [Apache License, Version 2.0](LICENSE). By submitting a pull request or other contribution to this repository, you agree that your contribution will be licensed under the Apache License, Version 2.0 (see Section 5 of `LICENSE`).
