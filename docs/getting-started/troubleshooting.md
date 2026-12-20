# Troubleshooting

## Application fails to start

- Confirm Python 3.12+ is active inside your virtual environment: `python --version`.
- Reinstall editable dependencies: `python -m pip install -e .`.
- Run `python -m pip check` to detect conflicting dependency versions.
- If global hotkeys fail to register, another program may already own `Ctrl+Alt+P` or `Ctrl+Alt+Q`. Override them with `PAWS_HOTKEY_TOGGLE` and `PAWS_HOTKEY_QUIT`.

## Monitoring cannot be enabled / tray icon missing

- Activity monitoring requires a visible system tray icon. Headless sessions or disabled Windows tray icons keep monitoring turned off and log `System tray is unavailable; activity monitoring will remain disabled.`.
- Ensure optional monitoring dependencies are installed: `python -m pip install -e ".[monitoring]"`.

## OCR worker unavailable or slow

- Verify `paddlepaddle`, `paddleocr`, `opencv-contrib-python`, and `mss` are installed inside `.venv`.
- Open **Privacy → System & Monitoring Diagnostics** to inspect the OCR worker state, PID, queue depth, dropped frames, error count, and crash count.
- On CPU-only hardware, warm PaddleOCR inference can take tens of seconds per changed frame. Because OCR runs in an isolated `spawn` subprocess with bounded queues (`max_queue_size=2`), the desktop pet and dashboard remain responsive.
- If a worker crashes or times out, the monitoring controller automatically restarts it (up to 3 restarts).

## Windows multiprocessing issues

- PAWS AI uses the `spawn` multiprocessing start method on Windows. Always launch via `paws-ai` or `python -m paws_ai` rather than importing internal worker code from an unguarded top-level script.

## Ollama unavailable or model missing

- Ensure Ollama is running (`http://127.0.0.1:11434` by default) or configure a custom endpoint via **Settings** or `PAWS_OLLAMA_BASE_URL`.
- Check installed models with `ollama list`. PAWS AI **never** downloads models automatically — pull your chosen model manually (`ollama pull qwen3:0.6b` for constrained RAM, or an embedding model such as `ollama pull all-minilm`).

## Insufficient RAM for local inference

- Before running a local model, PAWS AI checks available system RAM (and GPU VRAM when detectable) against the model size, context/KV-cache estimate, and a 1 GiB safety reserve.
- If free memory is insufficient, local inference is skipped cleanly with an explicit reason and PAWS AI continues using rule-based classification and deterministic analytics.
- Options: choose a smaller model (e.g., `qwen3:0.6b`), close memory-heavy apps, use a cloud provider with explicit consent, or stay in rules-only mode.

## Cloud provider authentication or privacy block

- **`Cloud provider blocked because local-only mode is enabled`:** disable **Local-only mode** and grant **Cloud consent** in **Settings** only if you intend to send bounded text metadata externally.
- **Authentication failure:** re-enter your API key in **Settings** (stored in Windows Credential Manager; existing keys are never shown back in the UI). For CI or headless overrides, set `PAWS_<PROVIDER>_API_KEY`.

## Dashboard resources or 3D pet not rendering

- Confirm `assets/pet/cat.glb`, `assets/branding/paws-ai-logo.png`, and `src/paws_ai/pet/rendering/web/scene.bundle.js` exist.
- If running from an installed wheel, reinstall with `python -m pip install --force-reinstall dist/*.whl` so data files under `share/paws_ai/assets` are populated.
- If running inside a restricted sandbox where Qt WebEngine fails to launch, test with `$env:QTWEBENGINE_DISABLE_SANDBOX = "1"`.

## Database initialization issues

- Default SQLite path: `%LOCALAPPDATA%\PAWS AI\activity.sqlite3` (override via `PAWS_ACTIVITY_DATABASE`).
- If a newer database schema version is opened by an older build, PAWS AI refuses to mutate it and raises a clear error rather than corrupting data.
- Back up `activity.sqlite3` before downgrading or experimenting with custom builds.
