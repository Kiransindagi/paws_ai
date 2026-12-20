# Phase 4 Architecture and Dependency Audit

## Status

The architecture audit was completed before Phase 4 application changes. The
implementation now reuses the audited monitoring, storage, privacy, settings,
and pet-event paths. Automated validation passes; real Ollama inference and
end-to-end Windows desktop behavior remain **NOT TESTED** because available
system-memory headroom is below the conservative model preflight requirement.

## Existing architecture and reuse points

| Area | Existing component | Phase 4 reuse |
| --- | --- | --- |
| Application lifecycle | `paws_ai/app.py`, `paws_ai/tray.py` | Attach and shut down the intelligence worker alongside the monitoring controller; keep user controls in the tray. |
| Foreground metadata and capture | `paws_ai/monitoring/windows.py`, `capture.py`, `pipeline.py` | Consume `ActivityObservation` produced by the existing pipeline; do not create another capture path. |
| OCR and change detection | `paws_ai/monitoring/ocr.py`, `vision.py` | Reuse locally extracted OCR only when the existing pipeline produces an observation. |
| Monitoring controls | `paws_ai/monitoring/service.py` | Preserve opt-in, pause/resume, background execution, and orderly shutdown. Pausing must also cancel and clear queued intelligence work. |
| Observation schema and persistence | `paws_ai/monitoring/models.py`, `database.py` | Extend existing observation classification fields and add a targeted update method; do not persist screenshots or add a second activity database. |
| Privacy and retention | `paws_ai/monitoring/exclusions.py`, `retention.py` | Preserve pre-capture exclusions, 24-hour detail retention, summary-before-delete behavior, and 40-day aggregate retention. Do not change retention in Phase 4. |
| Settings | `paws_ai/pet_preferences.py`, `pet_preferences_store.py`, `settings_dialog.py` | Follow the existing Qt settings pattern for persistent local-AI preferences without changing pet preferences. |
| Pet integration | `paws_ai/pet_events.py`, `behavior.py`, `pet_widget.py` | Extend the typed event contract and route analyzer events to the existing behavior controller; its priorities already protect user interaction and dragging. |
| Renderer | `paws_ai/rendering/renderer.py`, `paws_ai/rendering/web/animation_controller.js` | No renderer changes are needed for local classification. Existing behavior-to-clip mapping remains authoritative. |

`ActivityObservation` carries a timestamp, application/process metadata, window
title, optional OCR text, activity category, confidence, and idle state. The
SQLite schema does not contain screenshot/image fields. `ActivityMonitoringController`
performs pipeline work and persistence off the Qt UI thread. The activity
pipeline captures only after foreground/exclusion checks and meaningful screen
change; screenshots are transient in-memory values.

The existing database and `retention.py` already implement local daily
aggregates and the summary-before-deletion lifecycle. Those are pre-existing
behaviors, not Phase 4 additions. Phase 4 must not add AI-generated daily
summaries, weekly/monthly summaries, or permanent historical embeddings.

## Dependencies and runtime

- Required Python packages are declared in `requirements.txt`: PySide6 and
  pynput.
- Optional monitoring packages are declared in `requirements-monitoring.txt`:
  MSS, OpenCV, NumPy, pandas, PaddlePaddle, PaddleOCR, and Windows-only pywin32.
- The renderer uses Three.js and esbuild from `paws_ai/rendering/package.json`.
- No Ollama Python client or cloud-AI SDK is declared. A small standard-library
  HTTP client restricted to loopback can avoid adding an inference dependency.
- Ollama `0.33.3` was found running at `127.0.0.1:11434`. The local API reported
  these installed models: `qwen3:8b` (5.2 GB), `gemma4:latest` (9.6 GB),
  `qwen2.5-coder:7b` (4.7 GB), `qwen3:14b` (9.3 GB), and
  `qwen3-coder:30b` (18 GB). No model was loaded during inspection.

### Model selection and hardware constraint

The machine reports an RTX 3050 Laptop GPU with 4 GB VRAM and approximately
15.4 GB total system RAM. Available system memory fluctuated around 0.8–1.5 GB
during the initial inspection and measured about 2.8 GB on a later local API
recheck. `qwen3:8b` is the smallest installed general instruction candidate
inspected (8.2B parameters, Q4_K_M, 5.23 GB on disk); its weights exceed the
GPU's reported VRAM, and the current 2.8 GB free system memory is below the
conservative 6.23 GB preflight requirement (model size plus a 1 GiB reserve).

**No model is selected or benchmark-certified in this audit.** Loading or
benchmarking one under this observed memory pressure risks starving the desktop
application and other processes. Do not download models automatically. Keep
rule-based classification operational and defer real inference until adequate
memory headroom is available. Model latency and runtime memory consumption are
therefore **NOT TESTED**.

## Privacy and operational findings

- Monitoring is off by default. It can only be started through the tray or an
  explicit `PAWS_MONITORING_ENABLED=1` environment setting.
- Pause/resume is already supported. The intelligence layer must honor the same
  state, discard pending work on pause, and cancel an active local request where
  possible.
- Existing exclusions run before screen capture. Known sensitive applications,
  detectable lock screens, and configured sensitive title terms are excluded;
  OCR applies additional credential-pattern suppression. Detection is
  best-effort, as documented in `README.md`.
- Screenshots are held in memory and are not written to SQLite. OCR text is
  stored with detailed observations under the existing rolling 24-hour
  retention policy.
- Local inference must receive only bounded structured fields from an existing
  observation. It must never receive an image, open files, execute commands, or
  use a non-loopback endpoint. Logs must not contain OCR text, titles, prompts,
  or model responses.
- The monitoring controller and pet behavior system already execute away from
  one another. New inference must use a single bounded background worker, a
  cooldown/cache, and a cancellation path; it must not block Qt's UI thread or
  capture scheduling.

## Implementation and verification

- Capture, exclusions, OCR, schema ownership, and retention remain in their
  existing modules. Saved observations are handed to classification without a
  second monitoring or database pipeline.
- `paws_ai/intelligence/provider.py` provides loopback-only Ollama discovery
  and structured inference, with timeouts, cancellation, and explicit runtime
  failure states. No cloud AI dependency or model download was added.
- `classifier.py` applies configurable multi-signal rules first and validates
  model categories, confidence, and evidence against supplied fields.
- `service.py` performs classification off the UI thread with one worker, a
  bounded queue, duplicate caching, cooldowns, pause cancellation, and a
  conservative memory preflight.
- `analyzer.py` maintains bounded in-memory productivity signals. No new
  historical summaries or embeddings were introduced.
- Typed analyzer events are routed to the existing pet behavior controller;
  existing interaction priorities remain authoritative.
- Local AI and monitoring remain off until separately enabled. Preferences use
  the existing Qt settings mechanism.
- Automated checks passed: 111 Python unit tests, Python compilation,
  `pip check`, five renderer tests, and the renderer production build.
- Ollama/provider behavior is covered with mocks. Real model inference,
  runtime latency/memory benchmarking, and the complete live Windows
  classification flow remain **NOT TESTED**.

## Audit conclusion

The audited pipeline and privacy boundaries were reused without replacing the
monitoring system. Phase 4's rule-first classifier, bounded local inference
worker, observation update path, in-memory analyzer, persistent controls, and
typed pet-event integration are implemented and covered by automated tests.
The installed models are not currently safe to load under the observed free
memory; therefore real inference and end-to-end desktop verification remain
open gates, and Phase 4 must not be declared complete yet.
