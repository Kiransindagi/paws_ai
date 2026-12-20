# Changelog

All notable changes to PAWS AI are documented in this file.

## [Unreleased]

### Added
- Official PAWS AI branding logo integrated into the dashboard navigation rail, About card, window icon, and README.
- Modular light/dark productivity dashboard with six views (Overview, Activity, AI Insights, Memory, Pet Studio, Privacy), responsive compact reflow, 7-day capsule trend chart, interactive calendar, and daily goals (`QSettings`).
- Subprocess-isolated PaddleOCR worker (`spawn`) with bounded queues, RAM-only PNG downscaling, timeout/crash auto-restart, and parent watchdog.
- Universal `AIProvider` architecture supporting Ollama, LM Studio, llama.cpp, OpenAI, NVIDIA NIM, Google Gemini, and custom OpenAI-compatible endpoints, with DPAPI credential storage, dynamic RAM/VRAM suitability checks, and strict `local_only_mode` + cloud consent enforcement.
- Optional, opt-in semantic memory subsystem (`memory_embeddings`, schema v3) with compact `float32` BLOB storage, hybrid cosine + keyword + recency retrieval, automatic keyword fallback, privacy filtering, and transactional retention/deletion cascades.
- Authoritative activity taxonomy and live + historical productivity analytics with partial-expiry protection.
- Public documentation set under `docs/` and GitHub issue/PR templates.

### Changed
- Migrated package to standard `src/paws_ai/` layout with centralized resource resolution (`src/paws_ai/core/paths.py`) and wheel data bundling.
- Updated repository metadata and URLs to `https://github.com/Kiransindagi/paws_ai`.
- Removed obsolete unverified `monkey_idle.png` asset reference; production pet uses CC0 `assets/pet/cat.glb`.

### Notes
- Monitoring, AI inference, and semantic memory all remain **off by default**.
- Adopted Apache License 2.0 ([LICENSE](LICENSE), `Copyright 2026 Kiran Sindagi`) and added [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) with PEP 639 `Apache-2.0` wheel metadata.
