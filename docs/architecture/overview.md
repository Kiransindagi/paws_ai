# Architecture Overview

PAWS AI is a single-process Python 3.12 / PySide6 Windows desktop application organized under a standard `src/paws_ai/` package layout with an isolated worker subprocess for CPU-heavy OCR.

## High-Level System Architecture

```text
PAWS AI (src/paws_ai/)
├── app/            # Composition root, Qt lifecycle, tray icon, global hotkeys
├── core/           # Config (PAWS_*), paths, taxonomy, DPAPI credentials, diagnostics
├── monitoring/     # Opt-in foreground tracking, RAM-only capture, change diff, OCR subprocess, privacy
├── storage/        # SQLite WAL database (schema v3), retention & deletion cascades
├── intelligence/   # Classification, deterministic analytics, AI providers, summaries, semantic memory
├── dashboard/      # Modular light/dark PySide6 UI + async QThreadPool workers
└── pet/            # Frameless 3D desktop pet + Three.js QWebEngine renderer
```

## Runtime & Concurrency Boundaries

| Component | Thread / Process | Responsibility |
| --- | --- | --- |
| Qt GUI + `PetWidget` | Main thread | UI rendering, tray, global hotkey handling, 3D pet animation |
| `PawsActivityMonitor` | Background thread | Idle/window polling, exclusions, MSS RAM capture, OpenCV diff, SQLite writes |
| `PawsOCRWorker` | Dedicated Windows `spawn` subprocess | PaddleOCR inference over bounded queues (`max_queue_size=2`), `1280×720` PNG IPC, timeout/crash auto-restart (`max_restarts=3`), parent watchdog |
| `PawsActivityIntelligence` | Background daemon thread | Rule-first classification, bounded queue (`32`), optional provider refinement gated by RAM/rate-limit/suppression |
| `PawsSemanticMemory` | Lazy daemon thread | Non-blocking derived-memory ingestion (`queue.Queue(maxsize=16)`) |
| Dashboard `QThreadPool` | Worker pool | Async SQLite snapshot, analytics, timeline, and semantic memory reads (`500 ms` throttle, coalescing, stale `request_id` rejection) |
| Loopback HTTP server | Daemon thread | Serves bundled HTML, `scene.bundle.js`, and `cat.glb` to `QWebEngineView` |

## Monitoring Pipeline

1. **Idle & foreground detection** (`monitoring/capture/idle.py`, `windows.py`)
2. **Pre-capture exclusion** (`monitoring/privacy/exclusions.py`)
3. **RAM capture & diff** (`monitoring/capture/screen.py`, `vision.py`)
4. **OCR subprocess** (`monitoring/ocr/worker.py`, `processor.py`)
5. **Sensitive OCR filtering** (`monitoring/ocr/processor.py`)
6. **SQLite persistence** (`storage/database.py`)
7. **Asynchronous classification** (`intelligence/classification/`, `intelligence/service.py`)
8. **Deterministic analytics** (`intelligence/analytics/engine.py`)
9. **Daily summary & optional AI/memory context** (`intelligence/summaries/builder.py`)
10. **Async dashboard refresh** (`dashboard/workers.py`)

## AI Provider System

`intelligence/providers/base.py` defines the `AIProvider` `Protocol`, normalized request/response/embedding/health dataclasses, and error hierarchy. `AIProviderManager` (`manager.py`) centralizes:

- `local_only_mode` and `cloud_consent_granted` privacy enforcement
- Credential lookup via `core/credentials.py` (`WindowsCredentialStore` DPAPI, `EnvCredentialStore`)
- Dynamic RAM/VRAM suitability checks (`resources.py`)
- Capability negotiation (`text_generation`, `structured_json`, `embeddings`, `model_inventory`)
- Explicit fallback routing (never silent local-to-cloud)

Adapters: `ollama.py` (Ollama), `openai_compat.py` (OpenAI, NVIDIA NIM, LM Studio, llama.cpp, custom endpoints), and `gemini.py` (Google Gemini REST).

## Semantic Memory

`intelligence/memory/` stores concise derived summaries and optional little-endian `float32` embedding vectors inside SQLite (`memory_embeddings`). No separate vector database is used — `1,200 × 768-dim` vectors occupy ~5 MB total SQLite space and search in ~296 ms using NumPy cosine similarity. See [Semantic Memory](../user-guide/semantic-memory.md).

## Storage & Schema Migration (v2 → v3)

SQLite database at `%LOCALAPPDATA%\PAWS AI\activity.sqlite3` uses `WAL`, `synchronous = NORMAL`, `busy_timeout = 5000`, and schema `user_version = 3`.

Tables:
- `activity_observations` (detail rows, 24 h retention)
- `daily_summaries` (aggregate JSON + persisted analytics, 40-day retention)
- `summary_jobs` (retry queue for completed days)
- `memory_embeddings` (derived abstracts, SHA-256 `content_hash`, optional `float32` BLOB, 4 indexes)

### Upgrading from Schema v2 to v3

- Migration runs automatically and idempotently inside `ActivityStore.initialize()`.
- Existing `activity_observations`, `daily_summaries`, and `summary_jobs` rows are preserved verbatim.
- `delete_day()`, `delete_all_data()`, and `delete_expired_summaries()` cascade cleanly to `memory_embeddings` inside the same transaction.
- **Recommendation:** back up `%LOCALAPPDATA%\PAWS AI\activity.sqlite3` before upgrading to a new build, and never open a v3 database with an older v2-only binary (older versions refuse newer schema versions rather than corrupting data).

## Resource Resolution

`src/paws_ai/core/paths.py` centralizes paths for both editable checkouts and installed wheels:

- `branding_logo_path()` → `assets/branding/paws-ai-logo.png`
- `pet_model_path()` → `assets/pet/cat.glb`
- `renderer_html_path()` / `renderer_bundle_path()` → `paws_ai.pet.rendering/web/`
- `default_activity_database_path()` → `%LOCALAPPDATA%\PAWS AI\activity.sqlite3`
