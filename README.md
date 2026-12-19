# PAWS AI

PAWS AI is a local-first Windows desktop companion. Phase 1 provides the 3D
desktop pet; Phase 2 adds opt-in local activity capture, OCR, and retention.
Phase 3 adds personality-aware pet behavior and cursor interaction. Phase 4
adds rule-first activity classification, optional local Ollama inference, and
in-memory productivity signals. The analytics dashboard remains out of scope.

## Phase 1 architecture

- `paws_ai/app.py` owns application startup, Qt lifecycle, and tray actions.
- `paws_ai/pet_widget.py` hosts the transparent 3D pet, handles dragging, and
  wanders across the full active monitor, including near its edges.
- `paws_ai/rendering/renderer.py` embeds a local Three.js bundle in Qt WebEngine.
  The renderer serves only its HTML, JavaScript bundle, and GLB over loopback.
- `paws_ai/behavior.py` controls randomized pet states and whole-window movement.
  `paws_ai/rendering/web/animation_controller.js` maps those states to the cat's
  skeletal clips and cross-fades transitions. Three.js adds restrained breathing,
  sway, and movement anticipation without replacing the original materials.
- `paws_ai/pet_preferences.py` stores pet-only preferences with Qt settings;
  `paws_ai/settings_dialog.py` exposes them from the tray menu.
- `paws_ai/pet_events.py` defines typed future productivity events. They are not
  connected to the monitoring pipeline.
- `paws_ai/hotkeys.py` listens for global shortcuts and signals the Qt UI thread.
- `paws_ai/config.py` reads and validates settings from environment variables.
- `paws_ai/tray.py` provides pet visibility, movement pause, settings, and exit
  controls.
- `paws_ai/monitoring/` contains the opt-in capture, foreground-window metadata,
  idle detection, local OCR, screen-change detection, SQLite storage, and
  retention components.
- `assets/pet/cat.glb` is the production Vuena cat model; its CC0 license is in
  `assets/pet/LICENSE.txt`.
- `assets/monkey/monkey_idle.png` remains as an unused reference image. The old
  monkey model is no longer used.

New observations begin as `unclassified` and are classified asynchronously
while monitoring is enabled. Existing daily summaries remain local aggregates;
Phase 4 does not add generated historical summaries or recommendations.

## Install and run on Windows

Requires Python 3.12 or newer.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m paws_ai
```

Phase 2 monitoring dependencies are optional. Install them separately when you
want to enable local monitoring:

```powershell
python -m pip install -r requirements-monitoring.txt
```

Monitoring is **off by default**. Enable it from the PAWS AI tray menu, or set
`PAWS_MONITORING_ENABLED=1` before launch. The tray icon and tooltip show whether
monitoring is active; use **Pause local monitoring** to stop it. If the system
tray is unavailable, monitoring cannot be enabled.

On first use, PaddleOCR downloads its local inference model. Captures and OCR
are processed on this computer; screenshots are kept in memory only, and the
application does not send screenshots or extracted text to external APIs. MSS
captures desktop pixels within the foreground window's bounds, not an isolated
HWND surface; overlapping windows may therefore appear in a capture. Capture is
skipped when foreground bounds are unavailable. Idle periods record window
metadata without capturing pixels. OCR runs only after a significant screen
change.

Known password-manager processes, detectable lock screens, and windows with
sensitive title terms are excluded. OCR results containing common credential
labels or token formats are discarded. These checks are best-effort: window
metadata and OCR are not guaranteed to detect every sensitive application or
secret, so do not enable monitoring in situations where that limitation is
unacceptable.

Temporary observations, including OCR text, are stored in SQLite at
`%LOCALAPPDATA%\PAWS AI\activity.sqlite3` by default. Detailed records expire
after 24 hours; one local aggregate summary per completed day is retained for
40 days. Expired details are deleted only after their daily summary is
committed. No screenshots or permanent embeddings are stored.

Monitoring configuration (retention defaults match the required policy):

| Variable | Default | Description |
| --- | --- | --- |
| `PAWS_MONITORING_ENABLED` | `0` | Start monitoring automatically (`1`/`true`/`yes`/`on`) |
| `PAWS_CAPTURE_INTERVAL_SECONDS` | `5` | Base foreground-window capture interval |
| `PAWS_MAX_CAPTURE_INTERVAL_SECONDS` | `60` | Maximum interval after unchanged screens |
| `PAWS_IDLE_THRESHOLD_SECONDS` | `120` | Time without input before recording idle |
| `PAWS_IDLE_INTERVAL_SECONDS` | `60` | Sampling interval while idle |
| `PAWS_DETAIL_RETENTION_HOURS` | `24` | Rolling detailed-observation retention |
| `PAWS_SUMMARY_RETENTION_DAYS` | `40` | Daily-summary retention from generation |
| `PAWS_ACTIVITY_DATABASE` | `%LOCALAPPDATA%\PAWS AI\activity.sqlite3` | SQLite database path |
| `PAWS_DATA_DIR` | `%LOCALAPPDATA%\PAWS AI` | Default data directory when no database path is set |
| `PAWS_EXCLUDED_PROCESSES` | *(built-in sensitive apps)* | Additional comma-separated process names |
| `PAWS_SENSITIVE_TITLE_TERMS` | *(built-in sensitive terms)* | Additional comma-separated window-title terms |

After installing the monitoring dependencies above, run the complete test suite,
including monitoring tests, from PowerShell:

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
python -m unittest discover -s tests -v
Remove-Item Env:QT_QPA_PLATFORM
```

The monitoring tests use mocked window metadata and MSS frames; they do not
capture the user's desktop. `python -m compileall -q paws_ai tests` checks Python
syntax, `python -m pip check` checks installed Python dependency consistency,
and `npm run build --prefix paws_ai/rendering` rebuilds the checked-in Three.js
bundle.

The checked-in renderer bundle runs without Node.js. Renderer tests use Node's
built-in test runner. To run them and rebuild the bundle after editing the
renderer, install Node.js and run:

```powershell
npm ci --prefix paws_ai/rendering
npm test --prefix paws_ai/rendering
npm run build --prefix paws_ai/rendering
```

The pet starts in the lower-right area of the primary screen. It randomly walks
to screen-wide destinations, occasionally targets an edge, varies its walking
speed, and pauses for randomized idle behaviors. Its transparent window may
overhang monitor edges slightly so the visible cat can approach them. Left
mouse dragging moves the pet between monitors and pauses it briefly after
release. Renderer mouse input is reserved for dragging. The existing
`Ctrl+Alt+P` and `Ctrl+Alt+Q` global shortcuts remain unchanged.

The production GLB has a 19-bone rig, 13 skeletal clips, and embedded albedo and
ORM textures. It includes a 7,188-triangle LOD0 and a 2,452-triangle LOD1; the
desktop pet uses LOD1 to keep rendering costs low at its 190 × 190 pixel size.
The renderer preserves the model's materials and sRGB texture handling. Behavior
states map to clips as follows:

| Behavior | Animation |
| --- | --- |
| Idle | `idle` |
| Walking | `walk` |
| Jumping | `jump` (one-shot) |
| Thinking / curious | `idle_alt` |
| Sleeping | `sleep` |
| Excited | `run` |
| Working | `sit` |

Transitions cross-fade, repeated state updates do not restart a clip, and
unavailable clips fall back to an available idle/sit/walk clip. Procedural
whole-model breathing, sway, movement anticipation, and settling remain
delta-time based, capped at 24 rendered frames per second, reduced when the
system requests reduced motion, and paused while the pet window is hidden.

Default global shortcuts:

- `Ctrl+Alt+P`: show or hide the pet
- `Ctrl+Alt+Q`: exit

Configure shortcuts and movement using environment variables:

| Variable | Default | Description |
| --- | --- | --- |
| `PAWS_HOTKEY_TOGGLE` | `<ctrl>+<alt>+p` | Global show/hide shortcut (`pynput` format) |
| `PAWS_HOTKEY_QUIT` | `<ctrl>+<alt>+q` | Global exit shortcut (`pynput` format) |
| `PAWS_MOVEMENT_SPEED` | `85` | Base pet movement speed in pixels per second; each walk varies from 70% to 130% |
| `PAWS_MOVEMENT_INTERVAL_MS` | `16` | Movement update interval |

## Phase 3 companion behavior

Open **Pet settings...** from the system-tray menu to choose Playful, Calm, or
Curious behavior; enable or disable autonomous behavior and cursor interaction;
and adjust animation frequency, movement frequency, sleep behavior, and
interaction sensitivity. Preferences persist between launches with Qt settings.
Setting a frequency or sensitivity to zero disables that behavior.

Playful pets choose energetic states more often and walk slightly faster; Calm
pets rest and sleep more often and walk more slowly; Curious pets look around
and explore more often. Clicking triggers the available `call` clip, while a
completed drag produces a short curious reaction. The pet samples the local
cursor position at its existing pose-update cadence and eases its head/body
orientation in the renderer; cursor approach is occasional, range-limited, and
only starts when autonomous movement is due.

Behavior priorities keep user reactions above autonomous choices. Dragging and
hidden-window states suspend autonomous transitions; the renderer is paused
while hidden. The typed `PetEvent` boundary receives conservative focus,
inactivity, and break signals from the Phase 4 analyzer. Goal-completion events
remain available to future integrations and are not inferred from screen text.

The Vuena cat has actual clips `idle`, `idle_alt`, `walk`, `run`, `jump`, `eat`,
`sit`, `sleep`, `attack`, `call`, `hit`, `death`, and `assist`. This model has no
standalone blink or stretch clip; those motions are not fabricated.

| Behavior state | Animation |
| --- | --- |
| Idle | `idle` |
| Walking | `walk` |
| Jumping / goal completed | `jump` (one-shot) |
| Thinking / curious / looking | `idle_alt` |
| Sitting / working | `sit` |
| Eating | `eat` |
| Click interaction | `call` (one-shot) |
| Sleeping | `sleep` |
| Excited | `run` |

## Phase 4 activity intelligence

The monitor remains off until enabled separately from **Local AI settings...**
in the tray. Rule-based classification works without Ollama. The local-model
option defaults off; Ollama and a model must already be installed, and PAWS AI
never downloads either.

The classifier reuses the existing `ActivityObservation` pipeline and only
submits bounded application, window-title, optional OCR, timestamp, and prior
category fields. It never submits screenshots, opens files, executes commands,
or contacts a non-loopback host. Ollama requests are restricted to
`127.0.0.1:11434`, use JSON output, short context/output limits, and a request
timeout. Only one inference can run at a time. A bounded queue, duplicate
classification cache, inference cooldown, cancellation on pause, and a
conservative memory headroom check keep workload bounded.

Rule-based categories are `coding`, `learning`, `data_science`, `research`,
`job_search`, `communication`, `entertainment`, `administration`, `other`, and
`unknown`. An application name alone is not sufficient evidence. Ambiguous
observations may use Ollama only when local AI is enabled, a matching model is
installed, OCR use is allowed, and system memory meets the conservative
preflight requirement. Malformed or unsupported model output is rejected;
rule-based classification remains available when runtime, model, or memory
requirements are not met.

`ProductivityAnalyzer` keeps a bounded in-memory window for category durations,
focus sessions, application switching, inactivity, and possible distractions.
Communication and administrative activity are neutral; entertainment is marked
only as a *potential* distraction after repeated, confident observations.
Productivity events feed the existing pet behavior controller. These live
signals are not persisted as new summaries, and no Phase 4 dashboard is added.

The existing 24-hour detailed-observation retention and 40-day local daily
aggregate retention are unchanged. Screenshots remain in memory only; extracted
OCR remains subject to existing sensitive-content suppression and the 24-hour
detail retention. The daily aggregate implementation predates Phase 4; this
phase adds no LLM-generated daily, weekly, or monthly summaries and no permanent
embeddings.

Open **Local AI settings...** to choose an installed model, enable/disable
Ollama inference, set the minimum inference interval and confidence threshold,
disable OCR-based classification, or disable in-memory insights. Settings are
stored with Qt application preferences. Monitoring still requires its separate
explicit opt-in.

### Current local-runtime verification

Ollama `0.33.3` and several local models were discovered on the development
machine. The smallest installed general instruction candidate was `qwen3:8b`
(5.23 GB on disk). Free system memory was observed between 0.8 GB and 2.8 GB
while the RTX 3050 reported 4 GB VRAM, so loading or benchmarking the model was
intentionally avoided. Model latency, actual inference memory use,
and end-to-end Windows activity classification are **NOT TESTED**. See
[the Phase 4 architecture audit](docs/phase4-architecture-audit.md) for model
inventory and the selection rationale.
