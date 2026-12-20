# Development Setup

## Environment Setup

```powershell
git clone https://github.com/Kiransindagi/paws_ai.git
cd paws_ai
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[monitoring,dev]"
```

## Running Tests

### Offline Python suite

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
pytest -q -m "not requires_ollama"
Remove-Item Env:QT_QPA_PLATFORM
```

### Live Ollama tests (requires Ollama running locally)

```powershell
pytest tests/integration/test_ai_summary.py -v
```

### JavaScript renderer tests (requires Node.js)

```powershell
node --test src\paws_ai\pet\rendering\test\*.test.js
```

To rebuild `scene.bundle.js` after editing `src/paws_ai/pet/rendering/web/scene.js`:

```powershell
npm ci --prefix src/paws_ai/pet/rendering
npm run build --prefix src/paws_ai/pet/rendering
```

## Code Quality

```powershell
ruff check src tests
ruff format --check src tests
mypy src/paws_ai
```

## Building & Inspecting a Wheel

```powershell
python -m pip wheel --no-deps --no-build-isolation -w dist .
python -m zipfile -l dist/paws_ai-*.whl
```

Verify that the wheel includes:
- `paws_ai/pet/rendering/web/index.html` and `scene.bundle.js`
- `paws_ai-0.1.0.data/data/share/paws_ai/assets/pet/cat.glb` and `LICENSE.txt`
- `paws_ai-0.1.0.data/data/share/paws_ai/assets/branding/paws-ai-logo.png`

And excludes `assets/pet_candidates/`, `node_modules/`, databases, and local secrets.

## Adding a New AI Provider

1. Implement the `AIProvider` `Protocol` from `src/paws_ai/intelligence/providers/base.py` (or reuse `OpenAICompatibleAdapter` in `openai_compat.py` if compatible).
2. Declare accurate `ProviderCapabilities` (`text_generation`, `structured_json`, `embeddings`, `model_inventory`, `local_execution`, `requires_api_key`).
3. Register the provider configuration in `src/paws_ai/intelligence/providers/registry.py`.
4. Route all requests through `AIProviderManager` so privacy, consent, credential, and resource gates remain enforced.
5. Add mocked HTTP unit tests covering auth, structured JSON, usage extraction, timeouts, invalid responses, and privacy blocks. Never require real API keys in CI.

## Engineering History

For the consolidated engineering lifecycle and architectural rationale, see [DEVELOPMENT_LIFECYCLE.md](DEVELOPMENT_LIFECYCLE.md).
