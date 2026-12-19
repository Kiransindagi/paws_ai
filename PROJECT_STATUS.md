# PAWS AI — Project Status

**Date:** 2026-12-19
**Location:** `E:\projects\PAWS AI`
**Stack:** Python 3.12+, PySide6 (Qt), Qt WebEngine, Three.js, SQLite, PaddleOCR, local Ollama AI
**Type:** Local-first Windows desktop AI companion (opt-in monitoring, off by default)

---

## Architecture overview

- `paws_ai/app.py` — QApplication entry point. Creates PetWidget, ActivityIntelligenceController, ActivityMonitoringController, DashboardWindow, PetTray, GlobalHotkeys. Wires signals between monitoring, intelligence, and pet.
- `paws_ai/monitoring/service.py` — ActivityMonitoringController runs the pipeline in a daemon thread (start/stop/set_enabled/shutdown). Emits `monitoring_changed`, `activity_observed`, `observation_saved`, `error_occurred`.
- `paws_ai/monitoring/pipeline.py` — ActivityPipeline.poll(): idle detection, foreground window detection, privacy exclusion, screen capture, screen-change detection, OCR, Ollama AI classification via `chat_json()` with `qwen3:0.6b`, observation generation. Privacy excludes windows before capture; OCR credential suppression. Falls back to rule-based classification on LocalAIError.
- `paws_ai/monitoring/ocr.py` — OCRProcessor + PaddleOCRRecognizer. Credential pattern suppression (password, API key, JWT, GitHub token, sk- keys). Returns `OCRResult` with `suppressed_sensitive_content` flag.
- `paws_ai/monitoring/models.py` — WindowContext, CapturedFrame, OCRResult, ActivityObservation dataclasses. Timezone-aware timestamps, confidence/ocr_confidence in [0,1], non-negative duration.
- `paws_ai/monitoring/database.py` — ActivityStore: SQLite storage, schema version 2, 24h detail retention / 40-day summary retention. `build_daily_summary()` local aggregate helper.
- `paws_ai/config.py` — Settings dataclass with `from_environment()`. Env vars for monitoring, local AI, activity insights, retention, database path, excluded processes, sensitive titles, hotkeys, movement, capture intervals, idle threshold.
- `paws_ai/intelligence/provider.py` — LocalAIProvider: talks to Ollama only over fixed loopback `127.0.0.1:11434`. `check_runtime()`, `chat_json()` (POST /api/chat, format json, stream False, think False, keep_alive 30s, temperature 0.0, num_ctx 2048, num_predict 180), `cancel_current_request()`, `_request_json()`, `delete_model()`, `available_system_memory_bytes()`. `LocalAIError`, `InferenceCancelled`.
- `paws_ai/intelligence/service.py` — ActivityIntelligenceController(QObject): rule-first classification and analysis outside Qt UI thread via daemon thread. Bounded queue (max 32), 600s cache, cooldown, cancellation on pause, memory headroom check (`model.size_bytes + 1GiB reserve <= available memory`). Signals: `runtime_status_changed`, `insights_updated`, `pet_event_requested`, `classification_completed`, `error_occurred`.
- `paws_ai/intelligence/classifier.py` — ActivityClassifier: rule-first classification + model path. `model_input()`, `prompt_for_model()`, `from_model_response()`. Privacy: model sees only application, window_title, ocr_text (bounded to 4000/500/200 chars).
- `paws_ai/intelligence/settings.py` — LocalAISettings: `local_ai_enabled=False`, model_name="qwen3:8b", inference_interval_seconds=60, confidence_threshold=0.7, ocr_classification_enabled=True, activity_insights_enabled=True.
- `paws_ai/intelligence/settings_dialog.py` — LocalAISettingsDialog: QDialog for local AI preferences with Ollama runtime status display.
- `paws_ai/intelligence/summary.py` — SummaryPrompt.build(), validate_recommendations(), build_summary_with_optional_ai(), build_local_summary(). Privacy-bounded: model never receives window titles, OCR text, or per-observation records.
- `paws_ai/intelligence/analyzer.py` — ProductivityAnalyzer: conservative in-memory signals from classified observations. Generates PetEvents (PRODUCTIVITY_SESSION_STARTED/COMPLETED, LONG_WORKING_SESSION, BREAK_SUGGESTED, USER_INACTIVE).
- `paws_ai/intelligence/models.py` — ActivityCategory, ClassificationSource, ProductivitySignal, ActivityClassification, ClassifiedObservation, ProductivityInsights, FocusPeriod dataclasses/enums.
- `paws_ai/dashboard/data.py` — DashboardData: reads ActivityStore, returns DashboardSnapshot. DaySnapshot with active/idle/category seconds, ai_status, recommendations, model_name, productive/unproductive/neutral seconds, work_sessions, context_switch_count, idle_periods, productivity_trend, distraction_score.
- `paws_ai/dashboard/window.py` — DashboardWindow(QMainWindow): Liquid Glass aesthetic, six sections (Overview, Activity, AI Insights, Memory, Pet Studio, Privacy), DashboardWorkerManager for background QThreadPool operations.
- `paws_ai/analytics/engine.py` — AnalyticsEngine: compute_daily_analytics(), compute_rolling_history(). DailyAnalytics, WorkSession, ContextSwitch, IdlePeriod, RollingHistory dataclasses. Productive/unproductive/neutral category classification, 7-day trend, distraction score.
- `paws_ai/tray.py` — PetTray with QSystemTrayIcon menu.
- `paws_ai/hotkeys.py` — GlobalHotkeys via pynput for Ctrl+Alt+P (toggle pet) and Ctrl+Alt+Q (quit).
- `paws_ai/pet/` — pet widget (not fully read this session).

## What is working

- Rule-based activity classification (`coding`, `writing`, `reading`, `browsing`, `administrative`, `communication`, `data_entry`, `analysis`, `creative`, `entertainment`, `unclassified`) plus productivity signals (`productive`, `neutral`, `potential_distraction`, `inactive`, `unknown`).
- Activity pipeline end-to-end structure: capture → OCR → classification → store → signals.
- SQLite storage with schema versioning, WAL mode, retention (24h details / 40-day summaries), summary jobs with retry/failed states, explicit day/all-data deletion.
- Dashboard data layer (DashboardData → DashboardSnapshot) and analytics engine (daily + rolling history, trend, distraction score).
- Privacy controls: window-title exclusion before capture, OCR credential suppression, model receives only bounded application/window_title/ocr_text (no screenshots, no per-observation records to summary model).
- Local-only AI: provider hits `127.0.0.1:11434` only; memory preflight requires `model.size_bytes + 1GiB <= available memory`; no model downloading; no cloud provider code exists.
- Hotkeys (Ctrl+Alt+P toggle pet, Ctrl+Alt+Q quit), tray menu, settings dialog.
- Test suite: **232 tests passed** (previously 185 with 1 skipped — Ollama now available so the Ollama tests ran). Fixed: missing `Sparkline` export in `charts.py` (broke `test_dashboard_phase1`/`test_dashboard_window`), missing public `value_label` on `MetricCard`/`StatusIndicator`/`InsightPanel` (broke overview tests), sidebar item names now plain (broke sections-order test), added missing `assets/monkey/monkey_idle.png` test asset.

## What is broken / not tested / incomplete

| Item | Status | Details |
|------|--------|---------|
| Ollama runtime | Running (verified) | Ollama serve started (PID 32744), port 11434 listening. Models available: qwen3:0.6b, qwen3:8b, gemma4:latest, qwen2.5-coder:7b, qwen3:14b, qwen3-coder:30b. |
| Real Ollama inference | TESTED | `qwen3:0.6b` via `chat_json` returned valid structured JSON in ~4.4s (category: coding, confidence: high, source: classification). Memory headroom (~0.8-2.8GB free) still below conservative 6.23GB requirement for qwen3:8b on RTX 3050 4GB VRAM. |
| PySide6 / pywin32 | Not installed | Causes app runtime failures in system Python; venv Python works. |
| OpenLLM provider | Not implemented | No code exists for OpenLLM. Only Ollama LocalAIProvider is present. |
| NVIDIA provider | Not implemented | No code exists. NVIDIA Share/Web Helper processes running but they are NOT AI providers. Whether NVIDIA AI is cloud or local is undetermined — must be established before any use. |
| GUI freezing | Not fixed | Core problem: AI inference runs off UI thread via daemon thread, but GUI responsiveness during inference not verified. |
| Background OCR/inference | Partially done | Runs in daemon thread, but real-world behavior not validated. |
| Dashboard analytics | Data layer exists | DashboardWindow not validated end-to-end; visual quality (Liquid Glass) not tested. |
| Privacy controls | Code exists | Not validated against real data flow; no user-consent gate for cloud (no cloud providers exist, so N/A today). |
| Shutdown/recovery | Code exists | shutdown() methods present; not validated end-to-end. |
| Git repo | None | Project is not a git repository; no .git dir. State tracked via file inspection only. |
| LICENSE | Missing | No LICENSE file present. |
| Asset licenses | Gap | monkey.glb / monkey_idle.png have no license provenance (do not ship). cat.glb is CC0 cleared. |

## AI provider configuration

- **Only provider implemented:** `LocalAIProvider` → Ollama at `127.0.0.1:11434` (fixed loopback, no other endpoints).
- **Default model:** `qwen3:8b` (LocalAISettings). Pipeline classification uses `qwen3:0.6b` via `chat_json()` with `model_name` parameter.
- **Enabled by default?** `local_ai_enabled=False` (opt-in). `PAWS_LOCAL_AI_ENABLED` env var.
- **Memory preflight:** `model.size_bytes + 1GiB reserve <= available_system_memory_bytes()`.
- **Authentication:** none (local loopback only). No API keys stored or transmitted.
- **OpenLLM:** not configured, no code, no env vars.
- **NVIDIA:** no provider code, no configuration. NVIDIA Share/Web Helper processes detected but not AI providers. Cloud-vs-local determination pending.

## Security requirements (preserved verbatim)

1. Never print/expose API keys.
2. Never hardcode credentials.
3. Do not overwrite existing env vars.
4. Do not send private OCR/screenshot data to cloud providers without explicit consent.
5. Determine whether NVIDIA provider is cloud-based or local before using it.
6. Preserve local-only privacy settings.

## Next priorities (in order)

1. **Create PROJECT_STATUS.md** — document current state (this file).
2. **AI provider audit (Phase 2):** Confirm OpenLLM and NVIDIA provider status. Only Ollama exists. Determine if any NVIDIA AI capability is cloud or local before considering use. No new provider code without explicit authorization.
3. **Verify Ollama connectivity & test real inference:** Start Ollama, confirm `127.0.0.1:11434` responds, run `chat_json` with `qwen3:0.6b`, validate end-to-end pipeline with real model (respecting memory headroom).
4. **Phase 3 fixes:** GUI freezing during inference, background OCR/inference validation, dashboard analytics end-to-end, visual quality, privacy controls validation, shutdown/recovery validation.
5. **Phase 4 validation:** Run test suite after each change, validate real app end-to-end.
