# Contributing to PAWS AI

Thanks for helping. PAWS AI is a local-first Windows desktop companion. Please
read the [Code of Conduct](CODE_OF_CONDUCT.md) and [Security Policy](SECURITY.md)
first.

## Ground rules

- **Privacy is non-negotiable.** Monitoring stays opt-in and disabled by
  default. Never send screenshots, OCR text, window titles, or activity data to
  an external service. Ollama access must stay on loopback.
- **Never commit secrets** (`.env`, API keys, credentials) or user databases.
- **Preserve backwards compatibility** where reasonable, and add a regression
  test for every bug fix.

## Development setup

See [INSTALLATION.md](INSTALLATION.md) for the full setup. In short:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip install -r requirements-monitoring.txt   # optional
```

## Running the tests

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
python -m unittest discover -s tests -v
python -m compileall -q paws_ai tests
```

Renderer tests (requires Node.js):

```powershell
npm ci --prefix paws_ai/rendering
npm test --prefix paws_ai/rendering
```

Tests must not capture the real desktop. Use the existing fakes for window
metadata and screen frames.

## Common extension points

- **Behaviour states:** add a member to `PetBehavior` in `paws_ai/behavior.py`,
  give it a weight in the personality profile, and map it to a clip in
  `paws_ai/rendering/web/animation_controller.js`. Add a test in
  `tests/test_behavior.py`.
- **AI providers:** `paws_ai/intelligence/provider.py` defines the loopback
  Ollama client. A new provider must keep the same timeout, size-limit, and
  cancellation behaviour, and must never send data off-machine.
- **Classification rules:** `paws_ai/intelligence/classifier.py`. Rules must
  not classify by application name alone.
- **Vision and OCR:** `paws_ai/monitoring/vision.py` and `ocr.py`.

## Pull requests

1. Open an issue first for large changes.
2. Branch from `main`. Keep one logical change per commit.
3. Include tests and update the relevant docs.
4. Fill in the PR template. Note what you ran and what you could not run.

## Commit messages

Short imperative subject, then a body explaining *why*. Do not commit
generated files, virtual environments, or `node_modules`.
