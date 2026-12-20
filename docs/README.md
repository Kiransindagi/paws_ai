# PAWS AI Documentation

Welcome to the PAWS AI documentation. Everything here describes the current application without requiring prior development history.

## Getting Started

- [Installation Guide](getting-started/installation.md) — Python 3.12, Windows setup, optional monitoring dependencies, and editable install.
- [First Run](getting-started/first-run.md) — Launching PAWS AI, tray controls, global shortcuts, and enabling optional features.
- [Troubleshooting](getting-started/troubleshooting.md) — Solutions for startup, OCR worker, AI provider, memory, and packaging issues.

## User Guide

- [Dashboard](user-guide/dashboard.md) — Overview, Activity, AI Insights, Memory, Pet Studio, Privacy, and light/dark themes.
- [Screen Monitoring & OCR](user-guide/monitoring.md) — Opt-in capture, isolated OCR subprocess, change detection, and retention.
- [AI Providers](user-guide/ai-providers.md) — Configuring Ollama, LM Studio, llama.cpp, OpenAI, NVIDIA NIM, Google Gemini, or custom endpoints.
- [Semantic Memory](user-guide/semantic-memory.md) — Opt-in historical memory, hybrid retrieval, keyword fallback, and deletion controls.
- [Privacy & Security](user-guide/privacy.md) — Data handling, exclusions, local-only mode, credential storage, and known limitations.

## Architecture & Engineering

- [Architecture Overview](architecture/overview.md) — System components, threading/process boundaries, providers, semantic memory, and database migration guide.
- [Development Setup](development/setup.md) — Running tests, Ruff, MyPy, JavaScript renderer tests, building wheels, and adding providers.
- [Development Lifecycle](development/DEVELOPMENT_LIFECYCLE.md) — Complete consolidated engineering history and architectural decisions.
- [Release Checklist](release/release-checklist.md) — Pre-release verification across quality, security, packaging, UX, and repository readiness.

## Reference & Maintainer Docs

- [Apache License 2.0](../LICENSE)
- [Third-Party Notices](../THIRD_PARTY_NOTICES.md)
- [Third-Party Asset Licenses](ASSET_LICENSES.md)
- [Bug Tracker](BUG_TRACKER.md)
- [Test Report](TEST_REPORT.md)
