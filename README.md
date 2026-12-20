<p align="center">
  <img src="assets/branding/paws-ai-logo.png" alt="PAWS AI Logo" width="180" />
</p>

<h1 align="center">PAWS AI</h1>

<p align="center">
  <strong>Your intelligent desktop companion for understanding and improving productivity.</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12%2B-111214?logo=python&logoColor=white" alt="Python 3.12+" />
  <img src="https://img.shields.io/badge/Platform-Windows%2010%2F11-111214?logo=windows&logoColor=white" alt="Windows 10/11" />
  <img src="https://img.shields.io/badge/UI-PySide6%20%2B%20Three.js-111214" alt="PySide6 + Three.js" />
  <img src="https://img.shields.io/badge/Privacy-Local--First%20%26%20Opt--In-15803D" alt="Local-First & Opt-In" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache_2.0-15803D" alt="License: Apache 2.0" /></a>
</p>

<p align="center">
  <a href="#features">Features</a> ·
  <a href="#screenshots">Screenshots</a> ·
  <a href="#installation">Installation</a> ·
  <a href="#ai-providers">AI Providers</a> ·
  <a href="#privacy--security">Privacy</a> ·
  <a href="docs/README.md">Documentation</a>
</p>

---

## Overview

PAWS AI is a local-first Windows desktop companion that pairs an interactive 3D desktop pet with real-time, context-aware activity intelligence, built-in browser and application detection, privacy-filtered analytics, flexible local and free-tier cloud AI providers, and an optional semantic memory system.

Modern work is fragmented across editors, browsers, chats, and terminals. PAWS AI helps you see what you are actually doing — not just executable names like `msedge.exe` or `chrome.exe` — track learning and focus trends, and turn real daily activity into grounded, actionable insights **without turning your desktop into a surveillance tool or locking you into a paid cloud service**.

Monitoring, AI inference, and semantic memory all start **off by default**. Layered rule-based classification and deterministic analytics work out of the box with no API key, no GPU, no browser extension, and no internet connection.

---

## Features

### Implemented

- **Interactive 3D Desktop Pet** — Frameless, translucent, always-on-top Three.js cat companion (`assets/pet/cat.glb`, CC0 1.0) with skeletal cross-fade animations, drag-to-move across monitors, personality settings, global shortcuts, and Windows 11 DWM border/shadow suppression.
- **Built-In Real-Time Application & Browser Context Detection** — No browser extension required. Resolves friendly Windows app identities (Microsoft Edge, Google Chrome, Visual Studio Code, Antigravity IDE, Windows Terminal, PAWS AI, etc.), extracts active website domains and page titles via Windows UI Automation with window-title and privacy-filtered OCR fallbacks, and handles missing titles, protected processes, and tab switches safely.
- **Opt-In Screen Activity Monitoring** — Win32 foreground window and idle detection, RAM-only MSS capture, OpenCV screen-change gating, and bounded-queue PaddleOCR inside an isolated Windows `spawn` subprocess (with hidden-console suppression so no flashing terminal windows appear).
- **Privacy-Aware Filtering** — Pre-capture exclusions for lock screens, password managers, user-excluded apps and domains, and sensitive window titles; default email-body OCR suppression for webmail (Gmail / Outlook Web); plus regex suppression for passwords, OTPs, and credential/token formats.
- **4-Stage Context-Aware Classification & Learning Breakdown** — Combines deterministic app/domain rules (distinguishing e.g. YouTube learning vs. entertainment vs. job search, GitHub code review vs. docs vs. issues, Google Docs writing vs. reading, AI-assisted research/learning, research papers, maps, shopping, property search, and everyday tools), window-title/OCR context continuity, evidence-grounded LLM refinement (with small-model schema normalization and non-`unknown` fallback retention), and honest `unknown` only when evidence is genuinely empty or bare.
- **Deterministic Analytics & Real-Time Data Flow** — SQLite-backed source of truth with productive/neutral/unproductive breakdowns, learning mode tracking (passive, active, applied, research), work sessions, context-switch tracking, idle periods, and 7-day rolling trends. Never fabricates data or zero scores when no observations exist.
- **Local & Free-Tier Cloud AI Providers** — Provider-independent `AIProvider` interface supporting **Ollama** (with hybrid GPU+RAM offload and automatic fallback to the largest fitting installed model), **LM Studio**, **llama.cpp**, **Groq**, **OpenRouter**, **Google Gemini**, **NVIDIA NIM**, **OpenAI**, and **custom OpenAI-compatible** endpoints, with async **Test Connection** (including unsaved API key preview), DPAPI credential storage, local-only mode, and explicit cloud consent.
- **Optional Semantic Memory** — Opt-in SQLite storage (`memory_embeddings`, compact `float32` BLOBs) for derived summaries and patterns with hybrid cosine + keyword + recency retrieval, automatic keyword fallback, near-duplicate suppression, and transactional retention/deletion.
- **Context-Aware Insights & Coaching** — Grounded daily summaries, learning consistency, focus suggestions, and insights explicitly tagged by origin (`Measured`, `Deterministic`, `Memory`, or `AI`).
- **Editorial Desktop Dashboard** — PySide6 dashboard (Overview, Activity Timeline with classification reason/source/confidence inspector, Learning, AI Insights/Coach, Memory, Pet Studio, Privacy) with Light & Dark themes, interactive calendar, daily goals, zero raw OCR display, responsive layouts (`1440×900`, `1280×800`, `1024×680`), and async `QThreadPool` refreshes.
- **Automatic Historical Backfill** — On startup, safely reclassifies stale rule-based `unknown` observations (never modifying idle, sensitive-suppressed, or empty-title rows) and updates legacy `.exe` application labels.

### Planned (Not Yet Implemented)

- Faster CPU OCR model/ROI tuning to reduce warm frame processing latency.
- Optional SQLite encryption at rest.
- Binary installer / signed Windows release bundle.

---

## Screenshots

Captured from isolated sample data — zero personal activity, private titles, or OCR content.

| Overview (Light Theme) | Overview (Dark Theme) |
| --- | --- |
| ![PAWS AI Overview Light](docs/screenshots/dashboard-overview-light.png) | ![PAWS AI Overview Dark](docs/screenshots/dashboard-overview-dark.png) |

| Activity Timeline & Breakdown | AI Insights & Attribution |
| --- | --- |
| ![PAWS AI Activity](docs/screenshots/dashboard-activity.png) | ![PAWS AI Insights](docs/screenshots/dashboard-insights.png) |

| Opt-In Semantic Memory | Privacy & About PAWS AI |
| --- | --- |
| ![PAWS AI Memory](docs/screenshots/dashboard-memory.png) | ![PAWS AI Privacy and About](docs/screenshots/dashboard-privacy-about.png) |

---

## Architecture Overview

```text
PAWS AI (src/paws_ai/)
   |
   +-- Desktop Application (app/)
   |     +-- Lifecycle, System Tray, Global Hotkeys
   |
   +-- Monitoring (monitoring/)
   |     +-- Friendly App Identity, Foreground & Idle Detection (Win32)
   |     +-- Built-In Browser Context Detection (UI Automation, Title & OCR Domain)
   |     +-- Pre-Capture Privacy Exclusions (Apps, Domains, Titles, Webmail OCR)
   |     +-- RAM-Only Screen Capture (MSS) & Change Detection (OpenCV)
   |     +-- Isolated OCR Subprocess (spawn, PaddleOCR, hidden console, bounded queues)
   |
   +-- Intelligence (intelligence/)
   |     +-- 4-Stage Context-Aware Classifier & Authoritative Taxonomy
   |     +-- Deterministic Analytics, Learning Tracker & AI Coach
   |     +-- Universal AI Provider Manager (Local + Free/Cloud + DPAPI Credentials)
   |     +-- Context-Aware Daily Summaries
   |     +-- Optional Semantic Memory (NumPy + SQLite float32 BLOBs)
   |
   +-- Storage (storage/)
   |     +-- SQLite WAL (Schema v5: observations w/ domain & activity labels,
   |         summaries, jobs, memory_embeddings)
   |
   +-- Dashboard (dashboard/)
   |     +-- Modular Light/Dark PySide6 UI + Async QThreadPool Workers
   |
   +-- Desktop Pet (pet/)
         +-- Transparent QWidget + Local Loopback Three.js WebEngine Renderer
```

See [docs/architecture/overview.md](docs/architecture/overview.md) for concurrency boundaries, data flow, and schema v2 → v3 migration details.

---

## System Requirements

| Tier | OS | Python | RAM | GPU | Internet |
| --- | --- | --- | --- | --- | --- |
| **Minimum (Pet, Dashboard, Rules/Analytics, or Cloud AI)** | Windows 10/11 | 3.12+ | 4 GB | Not required | Only if using cloud AI |
| **Recommended (Monitoring + OCR + Small Local LLM)** | Windows 10/11 | 3.12+ | 16 GB+ | Optional (4 GB+ VRAM helps local LLMs) | First-time PaddleOCR model download only |

- **No local LLM required:** Use deterministic rules and analytics completely offline, or connect a cloud provider with explicit consent.
- **No automatic model downloads:** PAWS AI never pulls LLM or embedding models behind your back.
- **Disk space:** Core app is lightweight; installing optional `[monitoring]` dependencies (PaddlePaddle + PaddleOCR + OpenCV) requires substantial disk space.

---

## Installation

Open **Windows PowerShell**:

```powershell
# 1. Clone the repository
git clone https://github.com/Kiransindagi/paws_ai.git
cd paws_ai

# 2. Create and activate a Python 3.12 virtual environment
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip

# 3. Install core application
python -m pip install -e .

# 4. Optional: install local screen monitoring & OCR dependencies
python -m pip install -e ".[monitoring]"

# 5. Launch PAWS AI
paws-ai
```

You can also launch with `python -m paws_ai`, or install from `requirements.txt` / `requirements-monitoring.txt`.

### First-Time Setup

1. The 3D pet appears in the lower-right corner (`Ctrl+Alt+P` toggles visibility; `Ctrl+Alt+Q` quits).
2. Right-click the tray icon to open the **Dashboard**, **Settings**, or **Pause/Enable Monitoring**.
3. Monitoring stays **off** until you explicitly confirm enabling it.
4. On first use of monitoring OCR, PaddleOCR downloads its local inference models.

Full guide: [docs/getting-started/installation.md](docs/getting-started/installation.md) and [docs/getting-started/first-run.md](docs/getting-started/first-run.md).

---

## AI Providers

Configure providers inside **Dashboard → Settings** (or the tray menu). Every provider goes through `AIProviderManager`, which enforces privacy gates, credential lookup, capability negotiation, and resource suitability.

| Provider | Mode | Default Endpoint | Credentials | Embeddings |
| --- | --- | --- | --- | --- |
| **Ollama** | Local | `http://127.0.0.1:11434` | None | Yes |
| **LM Studio** | Local | `http://127.0.0.1:1234/v1` | Optional | Yes |
| **llama.cpp** | Local | `http://127.0.0.1:8080/v1` | Optional | Yes |
| **Custom OpenAI-Compatible** | Local or Cloud | `http://127.0.0.1:8000/v1` | Optional | Configurable |
| **Groq** | Cloud (free tier) | `https://api.groq.com/openai/v1` | API key (DPAPI) | No |
| **OpenRouter** | Cloud (free models) | `https://openrouter.ai/api/v1` | API key (DPAPI) | No |
| **Google Gemini** | Cloud (free tier) | `https://generativelanguage.googleapis.com/v1beta` | API key (DPAPI) | Yes |
| **NVIDIA NIM** | Cloud | `https://integrate.api.nvidia.com/v1` | API key (DPAPI) | Yes |
| **OpenAI** | Cloud | `https://api.openai.com/v1` | API key (DPAPI) | Yes |

### Privacy & Fallback Policy

- **`local_only_mode = True` by default:** blocks all cloud providers before any outbound request.
- **`cloud_consent_granted = False` by default:** explicit consent is also required before using cloud APIs.
- **No silent local-to-cloud fallback:** switching providers never silently relaxes privacy settings.
- **Smart local memory management:** Ollama checks hybrid GPU+RAM capacity and automatically falls back to the largest fitting installed model when a larger model cannot fit in memory.
- **Async Test Connection:** verify endpoints, credentials (including unsaved keys typed into the dialog), and model availability directly from Settings without freezing the UI.
- **Secure keys:** API keys are stored in **Windows Credential Manager** (DPAPI), never in SQLite or `QSettings`, and never displayed back in the UI.
- **No provider configured:** rule-based classification, deterministic analytics, and keyword-based memory fallback continue working normally.

See [docs/user-guide/ai-providers.md](docs/user-guide/ai-providers.md) for detailed setup and official API references.

---

## Privacy & Security

- **User-controlled:** Monitoring, AI inference, and semantic memory all default to **off**.
- **RAM-only screenshots:** Never persisted to disk.
- **Best-effort filtering:** Excludes lock screens, password managers, user-excluded applications and domains, sensitive window titles, webmail OCR content (Gmail / Outlook Web by default), and credential/token patterns in OCR text. Filtering is best-effort and cannot guarantee detection of every sensitive application or secret.
- **No browser extension required:** Built-in Windows UI Automation and title/OCR domain extraction avoid broad browser permissions, cookies, history, or form-value collection.
- **Local storage:** SQLite database at `%LOCALAPPDATA%\PAWS AI\activity.sqlite3` (`WAL` mode). Detailed observations (including non-suppressed OCR text) expire after **24 hours** once summarized; daily summaries and opt-in semantic memories expire after **40 days**.
- **No raw OCR in memory or dashboard:** Semantic memory stores only derived summaries and optional `float32` vectors, and excludes PII/credential patterns.
- **Explicit deletion:** Confirmed controls for deleting a single day, a single memory, all semantic memories, or all local data.

Full details and known limitations: [docs/user-guide/privacy.md](docs/user-guide/privacy.md) and [SECURITY.md](SECURITY.md).

---

## Configuration Reference

All defaults are documented in [.env.example](.env.example). Copy it to `.env` only when overriding settings via environment variables.

### Application & Hotkeys

| Variable | Default | Description |
| --- | --- | --- |
| `PAWS_HOTKEY_TOGGLE` | `<ctrl>+<alt>+p` | Toggle desktop pet visibility |
| `PAWS_HOTKEY_QUIT` | `<ctrl>+<alt>+q` | Quit PAWS AI cleanly |
| `PAWS_MOVEMENT_SPEED` | `85.0` | Pet walking speed (pixels/sec) |
| `PAWS_MOVEMENT_INTERVAL_MS` | `16` | Animation timer interval (ms) |
| `PAWS_DATA_DIR` | `%LOCALAPPDATA%\PAWS AI` | User-writable data directory |
| `PAWS_ACTIVITY_DATABASE` | `%LOCALAPPDATA%\PAWS AI\activity.sqlite3` | SQLite database file path |

### Monitoring & Retention

| Variable | Default | Description |
| --- | --- | --- |
| `PAWS_MONITORING_ENABLED` | `0` | Start monitoring at launch (`1` requires visible tray) |
| `PAWS_CAPTURE_INTERVAL_SECONDS` | `5.0` | Base capture interval while active |
| `PAWS_MAX_CAPTURE_INTERVAL_SECONDS` | `60.0` | Backoff cap for unchanged screens |
| `PAWS_IDLE_THRESHOLD_SECONDS` | `120.0` | Inactivity threshold for idle state |
| `PAWS_IDLE_INTERVAL_SECONDS` | `60.0` | Sampling interval while idle |
| `PAWS_DETAIL_RETENTION_HOURS` | `24` | Detail observation retention after summary commit |
| `PAWS_SUMMARY_RETENTION_DAYS` | `40` | Daily summary retention |
| `PAWS_EXCLUDED_PROCESSES` | *(built-in defaults)* | Extra comma-separated excluded executables |
| `PAWS_SENSITIVE_TITLE_TERMS` | *(built-in defaults)* | Extra comma-separated excluded title terms |

### AI Providers

| Variable | Default | Description |
| --- | --- | --- |
| `PAWS_LOCAL_AI_ENABLED` | `0` | Enable AI-assisted classification |
| `PAWS_ACTIVITY_INSIGHTS_ENABLED` | `0` | Enable AI-generated daily summary recommendations |
| `PAWS_AI_PROVIDER` | `ollama` | Primary provider ID |
| `PAWS_AI_FALLBACK_PROVIDER` | *(empty)* | Optional explicit fallback provider ID |
| `PAWS_AI_FALLBACK_MODEL` | *(empty)* | Optional fallback model name |
| `PAWS_LOCAL_ONLY` | `1` | Block all cloud providers when `1` |
| `PAWS_CLOUD_CONSENT` | `0` | Explicit consent for cloud metadata transmission |
| `PAWS_OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Ollama endpoint |
| `PAWS_LMSTUDIO_BASE_URL` | `http://127.0.0.1:1234/v1` | LM Studio server endpoint |
| `PAWS_LLAMACPP_BASE_URL` | `http://127.0.0.1:8080/v1` | llama.cpp server endpoint |
| `PAWS_CUSTOM_AI_BASE_URL` | `http://127.0.0.1:8000/v1` | Custom OpenAI-compatible endpoint |

### Semantic Memory

| Variable | Default | Description |
| --- | --- | --- |
| `PAWS_SEMANTIC_MEMORY_ENABLED` | `0` | Enable opt-in semantic memory |
| `PAWS_EMBEDDING_PROVIDER` | *(empty = primary)* | Override embedding provider ID |
| `PAWS_EMBEDDING_MODEL` | *(empty = safe default)* | Embedding model name (never auto-downloaded) |
| `PAWS_MEMORY_RETENTION_DAYS` | `40` | Semantic memory retention (`1–365`) |

---

## Troubleshooting

- **App fails to start / missing packages:** verify Python 3.12+ and run `python -m pip check`.
- **OCR worker unavailable:** install `.[monitoring]` and inspect **Privacy → System & Monitoring Diagnostics**.
- **Ollama unavailable / model missing:** ensure Ollama is running and pull models manually (`ollama list`, `ollama pull <model>`).
- **Insufficient RAM:** choose a smaller model (e.g., `qwen3:0.6b`), use rules-only mode, or configure a consented cloud provider.
- **Cloud auth / privacy block:** check **Local-only mode**, **Cloud consent**, and re-enter your API key in **Settings**.

Full troubleshooting guide: [docs/getting-started/troubleshooting.md](docs/getting-started/troubleshooting.md).

---

## Development

```powershell
# Install dev & monitoring extras
python -m pip install -e ".[monitoring,dev]"

# Offline Python tests
$env:QT_QPA_PLATFORM = "offscreen"
pytest -q -m "not requires_ollama"
Remove-Item Env:QT_QPA_PLATFORM

# JavaScript renderer tests (requires Node.js)
node --test src\paws_ai\pet\rendering\test\*.test.js

# Lint, type check, and wheel build
ruff check src tests
mypy src/paws_ai
python -m pip wheel --no-deps --no-build-isolation -w dist .
```

See [docs/development/setup.md](docs/development/setup.md) and [CONTRIBUTING.md](CONTRIBUTING.md).

---

## Contributing

Contributions are welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md), and [SECURITY.md](SECURITY.md) before opening an issue or pull request.

---

## License

PAWS AI source code is licensed under the **Apache License, Version 2.0** (`Copyright 2026 Kiran Sindagi`). See [LICENSE](LICENSE) for the full license text.

Under Apache License 2.0, you may use, modify, and distribute this software (including commercially) with copyright, license, and notice preservation, provided on an **"as is" basis without warranty**.

Third-party libraries and assets retain their original licenses — see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and [docs/ASSET_LICENSES.md](docs/ASSET_LICENSES.md). In particular, the production 3D cat model (`assets/pet/cat.glb`) is CC0 1.0 Universal under [assets/pet/LICENSE.txt](assets/pet/LICENSE.txt), and the bundled Three.js renderer library (`scene.bundle.js`) is licensed under the MIT License.

---

## Acknowledgements

Built with [PySide6](https://doc.qt.io/qtforpython-6/), [Three.js](https://threejs.org/), [NumPy](https://numpy.org/), [pynput](https://github.com/moses-palmer/pynput), [MSS](https://github.com/BoboTiG/python-mss), [OpenCV](https://opencv.org/), [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR), and the CC0 *Cute Pets & Wildlife FREE Sample* cat model by Vuena.
