# PAWS AI — Day 2 / Part 7 Semantic Memory Report

**Date:** 2026-12-20  
**Scope:** Optional, privacy-conscious semantic memory, contextual retrieval, SQLite schema v2 → v3 migration, multi-provider embedding integration, dashboard Memory page controls, benchmarks, and full regression validation.  
**Strict boundaries honored:** No raw screenshots or raw OCR stored/embedded, no separate vector DB, no auto-enabled cloud embeddings, no auto-downloaded models, no blocking GUI or monitoring threads, no replacement of deterministic analytics with LLM numbers, no dashboard redesign, and zero mutation to the live user database.

---

## 1. Git Safety & Part 6 Checkpoint

- Committed completed Day 2 / Part 6 dashboard stabilization work cleanly as **`18f1383`** (`Checkpoint: Day 2 Part 6 dashboard stabilization and regression fixes`, 19 files changed, including final removal of externally deleted `assets/monkey/monkey_idle.png`).
- Working tree was verified clean before starting Part 7.

---

## 2. Semantic Memory Subsystem Architecture

Added `src/paws_ai/intelligence/memory/` (9 strictly-typed modules, **0 MyPy errors**, **0 Ruff errors**):

| Module | Responsibility |
|---|---|
| `models.py` | `MemoryType`, `RetrievalMode`, `MemoryCandidate`, `MemoryRecord`, `RetrievedMemory`, `MemoryStatus`, `IngestReport`, `DimensionMismatchError` |
| `deduplication.py` | Abstract normalization (600-char cap), SHA-256 `content_hash`, stopword-filtered keyword extraction, batch deduplication, and `is_sensitive_text()` (reusing OCR sensitive/credential regexes, default excluded apps/terms, plus email/SSN/card-like patterns) |
| `summarization.py` | Pure derived abstract generation from `DailySummary`, `DailyAnalytics`, filtered recommendations, and user-approved goals — never raw OCR, screenshots, or window titles |
| `embeddings.py` | Provider-agnostic `EmbeddingClient` over `AIProviderManager` (`local_only_mode`, `cloud_consent_granted`, credentials, installed-model check, RAM suitability check, zero auto-download), plus compact little-endian `float32` BLOB packing/unpacking (`numpy 1.26.4`) |
| `repository.py` | Transactional SQLite CRUD over `memory_embeddings` with atomic `save_batch()` rollback, dimension compatibility validation (`DimensionMismatchError`), hash lookup, and storage size estimation |
| `retrieval.py` | Hybrid retrieval blending vectorized NumPy cosine similarity, keyword/category Jaccard overlap, exponential recency decay, and type weights; relevance gating (never ranks on recency alone); near-duplicate suppression; automatic `keyword_fallback` mode when embeddings are unavailable or mismatched |
| `retention.py` | `MemoryRetentionManager` for expired-row deletion and orphan cleanup (`purge_orphaned_summary_memories()`) |
| `service.py` | `SemanticMemoryService` enforcing opt-in gating, bounded non-blocking background worker (`queue.Queue(maxsize=16)`, daemon thread `PawsSemanticMemory`), clean shutdown, status diagnostics, and prompt-context formatting |
| `__init__.py` | Public module exports |

---

## 3. SQLite Schema v2 → v3 Migration & Transactional Cascade

Updated `src/paws_ai/storage/database.py` (`_SCHEMA_VERSION = 3`) and `src/paws_ai/storage/retention.py`:

- **Safe idempotent migration:** existing v1/v2 `activity_observations`, `daily_summaries`, and `summary_jobs` tables and rows are preserved unchanged.
- **New table `memory_embeddings`:**
  - `memory_id TEXT PRIMARY KEY`
  - `memory_type TEXT NOT NULL CHECK (...)` (`daily_summary`, `work_session`, `focus_pattern`, `distraction_pattern`, `goal_context`, `recommendation_outcome`)
  - `memory_date TEXT NOT NULL`
  - `content_hash TEXT NOT NULL UNIQUE`
  - `abstract TEXT NOT NULL`
  - `keywords_json TEXT NOT NULL DEFAULT '[]'`
  - `metadata_json TEXT NOT NULL DEFAULT '{}'`
  - `embedding_blob BLOB` (compact little-endian `float32` vector)
  - `embedding_dimension INTEGER NOT NULL DEFAULT 0`
  - `embedding_model TEXT NOT NULL DEFAULT ''`
  - `provider_id TEXT NOT NULL DEFAULT ''`
  - `created_at_utc`, `updated_at_utc`, `expires_at_utc TEXT NOT NULL`
- **Indexes:** `idx_memory_date`, `idx_memory_type_date`, `idx_memory_expires`, `idx_memory_provider_dim`.
- **Transactional cascade guarantees:**
  - `delete_day(date)` deletes linked `memory_embeddings` inside the same transaction (preserving exact return keys `{"observations", "summaries", "jobs"}` for backward compatibility).
  - `delete_all_data()` deletes all `memory_embeddings` inside the same transaction (returning `"memories"` count as well).
  - `delete_expired_summaries(now)` deletes `memory_embeddings` matching expired summary dates in the same transaction.
  - `delete_expired_memories(now)` removes expired rows and is wired into `RetentionManager.run(now)` (`MaintenanceReport.memories_deleted: int = 0`).
  - `next_maintenance_deadline()` includes `MIN(expires_at_utc) FROM memory_embeddings`.

---

## 4. Configuration, Provider Integration & Privacy Enforcement

Added opt-in non-secret settings inside existing `Settings`, `LocalAISettings`, `LocalAISettingsStore`, and `.env.example`:

- `PAWS_SEMANTIC_MEMORY_ENABLED=0` (strictly **opt-in**, default `False`)
- `PAWS_EMBEDDING_PROVIDER=` (empty = inherit primary provider)
- `PAWS_EMBEDDING_MODEL=` (empty = provider safe default, e.g., `all-minilm` for Ollama, `text-embedding-3-small` for OpenAI, `text-embedding-004` for Gemini; never auto-downloaded)
- `PAWS_MEMORY_RETENTION_DAYS=40` (validated `1.0–365.0`)

Privacy guarantees enforced at every layer:
- Cloud embeddings blocked in `local_only_mode=True` and when `cloud_consent_granted=False`.
- Disabling semantic memory stops all generation, embedding calls, prompt injection, and retrieval immediately.
- Sensitive text (passwords, OTPs, API keys, emails, SSNs, card-like numbers, excluded process names, sensitive title terms) is excluded before storage or embedding.
- No raw screenshots, raw OCR text, or window titles ever enter `memory_embeddings` or `historical_memory_context`.

---

## 5. Context-Aware Intelligence & Memory Page Controls

- **`SummaryPrompt.build()` (`src/paws_ai/intelligence/summaries/builder.py`):**
  - Default output without `memory_context` is byte-for-byte unchanged (preserving all existing privacy tests).
  - When `memory_context` is supplied, adds compact `historical_memory_context` (`date`, `type`, `abstract`) and instructs the model to distinguish today's measured analytics from past summaries and never fabricate history.
  - `build_summary_with_optional_ai(..., memory_service=...)` retrieves relevant historical context when enabled and schedules non-blocking ingestion afterward without allowing memory errors to break summary generation or retention.
- **Dashboard Insights (`src/paws_ai/dashboard/data.py`, `components/cards.py`):**
  - Added `"Memory"` `InsightBasis` with soft violet pill styling (`#F3E8FF` / `#6B21A8`) clearly separated from `Measured`, `Deterministic`, and `AI`.
  - Memory insights appear only when `semantic_memory_enabled=True` and relevant prior memories exist.
- **Memory Page (`src/paws_ai/dashboard/pages/memory.py`, `workers.py`, `window.py`, `app/bootstrap.py`):**
  - Preserved all existing "Stored Daily Summaries" controls and widget attributes.
  - Added opt-in "Semantic Memory (Opt-In)" card with enable/disable checkbox, status/count/size readout, active embedding provider/model label, inspectable summary table (`Date`, `Type`, `Derived Summary`, `Provider / Model`), confirmed single-memory delete, and confirmed Clear All Memories.
  - Snapshot loading of memory records & status runs off the GUI thread via `SnapshotWorker`.

---

## 6. Measured Performance & Storage Benchmarks

Measured on temp SQLite databases using `numpy 1.26.4` (`float32` BLOB storage, 10-query average):

| Memory Count | Vector Dim | Reference Model | Batch Insert | Avg Retrieve Latency | Payload Size | Total SQLite File |
|---:|---:|---|---:|---:|---:|---:|
| 400 | 384 | `all-minilm` | 107.8 ms | **63.95 ms** | 668.4 KB | **964.0 KB** |
| 400 | 768 | `nomic-embed-text` | 177.6 ms | **100.92 ms** | 1,268.4 KB | **1,764.0 KB** |
| 1,200 | 384 | `all-minilm` | 301.4 ms | **185.30 ms** | 2,006.0 KB | **2,752.0 KB** |
| 1,200 | 768 | `nomic-embed-text` | 508.8 ms | **296.32 ms** | 3,806.0 KB | **5,156.0 KB** |

*Note: Retrieval time is dominated by per-query SQLite BLOB deserialization into Python floats; even at 1,200 × 768-dim vectors, total DB size stays **5.04 MB**, confirming **no dedicated vector database is justified**.*

- **Constrained 4 GB RAM scenario (no embedding model installed):** `stored=2`, `embedded=0`, `fallback=2`, `dedup_skipped=2`, `retrieve_mode=keyword_fallback`, clear diagnostic reason returned, zero model downloads, zero crashes.
- **Local Ollama read-only check:** `available=True`, `version=0.33.3`, installed models `['qwen3:0.6b', 'qwen3:8b', 'gemma4:latest', 'qwen2.5-coder:7b', 'qwen3:14b', 'qwen3-coder:30b']` (no dedicated embedding model installed; nothing downloaded automatically).

---

## 7. Regression Validation Results

Skipped tests are reported **separately** and never counted as passed.

| Check | Passed | Skipped | Failed | Duration / Notes |
|---|---:|---:|---:|---|
| Full offline Python suite (`pytest`) | **325** | **2** | **0** | `158.04 s` (+ `17` subtests passed). Skips: `LiveOllamaSummaryTests`, `LiveSubprocessPaddleOCRTests`. |
| Semantic memory suites (`test_semantic_memory.py`, `test_memory_dashboard.py`) | **18** | **0** | **0** | `5.44 s` (generation, storage, migration, rollback, retrieval, privacy, multi-provider, retention, UI controls) |
| Live Ollama integration (`test_ai_summary.py`) | **9** | **0** | **0** | `35.24 s` |
| JavaScript renderer tests (`node --test`) | **5** | **0** | **0** | `228 ms` |
| Ruff (`check` on all 25 Part 7 Python files) | **0 errors** | — | — | `All checks passed!` |
| MyPy (`src/paws_ai/intelligence/memory` + `src/paws_ai/dashboard`) | **0 errors** | — | — | `Success: no issues found in 32 source files` |
| App startup/shutdown smoke test (`bootstrap.main()`) | **`rc=0`** | — | — | `3,214.1 ms`, `semantic_memory_enabled=False`, `retention_days=40.0`, temp DB created at `user_version=3` with `memory_embeddings` |
| Live DB read-only integrity check | **Intact** | — | — | `%LOCALAPPDATA%\PAWS AI\activity.sqlite3`: `user_version=2`, `activity_observations=38`, `daily_summaries=2`, `summary_jobs=2` (untouched) |

---

## 8. Remaining Items / Next Step (After Review)

- Part 7 changes remain ready to checkpoint cleanly in Git once reviewed.
- Future optimization candidate: store pre-packed `np.ndarray` buffer or skip `tolist()` roundtrip inside `repository.py` to cut `1,200 × 768` retrieval latency from `~296 ms` to single-digit milliseconds if needed.
- Optional user action: pull `all-minilm` (~45 MB) locally in Ollama if vector retrieval is desired; keyword fallback works fully without it.
- Release preparation intentionally **not started** pending review of Part 7.
