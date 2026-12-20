# Semantic Memory

Semantic memory is an **optional, opt-in** feature (`PAWS_SEMANTIC_MEMORY_ENABLED=0` by default) that lets PAWS AI retrieve relevant historical productivity context across days.

## What is stored

Only concise, derived summaries and optional compact `float32` vectors are stored in SQLite (`memory_embeddings` inside `activity.sqlite3`):

- Daily productivity summaries (`daily_summary`)
- Sustained work-session summaries (`work_session`)
- Focus and context-switching patterns (`focus_pattern`)
- Distraction patterns (`distraction_pattern`)
- Filtered recommendation outcomes (`recommendation_outcome`)
- User-approved daily goals (`goal_context`)

**Never stored or embedded:** raw screenshots, raw OCR text, window titles, passwords, OTPs, API keys, emails, SSNs, card-like numbers, or excluded-app content.

## Embedding providers & fallback

- Uses the same `AIProviderManager` abstraction as generation, respecting `local_only_mode`, `cloud_consent_granted`, credentials, installed-model checks, and RAM suitability.
- Default embedding model names (when not overridden):
  - Ollama: `all-minilm`
  - OpenAI: `text-embedding-3-small`
  - Gemini: `text-embedding-004`
  - NVIDIA NIM: `nvidia/nv-embedqa-e5-v5`
  - LM Studio: `text-embedding-nomic-embed-text-v1.5`
  - llama.cpp: `nomic-embed-text`
- PAWS AI **never** downloads embedding models automatically.
- If no embedding model is installed or available, PAWS AI stores derived text summaries and automatically falls back to deterministic **keyword + category + recency** retrieval (`keyword_fallback`).

## Hybrid ranking

When embeddings are available, retrieval combines:

- Vectorized NumPy cosine similarity (`55%`)
- Keyword/category Jaccard overlap (`20%`)
- Exponential recency decay (`15%`)
- Memory type weight (`10%`)

Relevance gating prevents unrelated old or new memories from appearing based on recency alone, and near-duplicate entries are suppressed.

## Controls & deletion

Open the **Memory** page to:

- Enable or disable semantic memory (disabling immediately stops generation, embedding calls, prompt injection, and retrieval).
- View active embedding provider/model, stored count, embedded count, and storage size.
- Inspect every stored derived summary.
- Delete an individual memory (with confirmation) or clear all memories (with confirmation).

Default retention is **40 days** (configurable via `PAWS_MEMORY_RETENTION_DAYS`, range `1–365`). Deleting a day or expiring a summary removes linked memories inside the same SQLite transaction.
