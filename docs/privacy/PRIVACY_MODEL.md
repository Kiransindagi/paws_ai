# PAWS AI — Privacy Model

**Version:** 2026-12-19
**Status:** Documented (matches implemented codebase)

---

## Privacy Principles

1. **Local-first by default** — All processing happens on the user's machine
2. **Opt-in monitoring** — Capture is disabled until explicitly enabled
3. **Data minimization** — Only necessary data is captured, processed, and retained
4. **No cloud transmission** — No screenshots, OCR text, window titles, or activity data leave the machine
5. **Transparent retention** — Clear policies with automatic enforcement
6. **User control** — Explicit deletion controls for all data

---

## Data Flow & Minimization Layers

### Layer 1: Capture (Monitoring Pipeline)

```
User Desktop
     │
     ▼
┌────────────────────────────────────────────┐
│  Foreground Window Detection (Win32)       │
│  • Process name, window title, bounds      │
│  • NO pixel capture yet                    │
└────────────────────┬───────────────────────┘
                     │
                     ▼
┌────────────────────────────────────────────┐
│  ExclusionPolicy (paws_ai/monitoring/      │
│  exclusions.py)                            │
│  • Built-in: password managers, lock       │
│    screens, sensitive title terms          │
│  • User-extensible via env vars            │
│  • Decision: EXCLUDE → no capture,         │
│    emit "excluded" observation             │
└────────────────────┬───────────────────────┘
                     │ (not excluded)
                     ▼
┌────────────────────────────────────────────┐
│  MSS Screen Capture (capture.py)           │
│  • Captures ONLY foreground window bounds  │
│  • NOT full screen, NOT isolated HWND      │
│  • Overlapping windows MAY appear          │
│  • Pixels in memory ONLY (never disk)      │
└────────────────────┬───────────────────────┘
                     │
                     ▼
┌────────────────────────────────────────────┐
│  Screen Change Detection (vision.py)       │
│  • Perceptual hash / pixel diff            │
│  • Unchanged → emit "unchanged" observation│
│    (no OCR, no classification)             │
│  • Changed → proceed to OCR                │
└────────────────────┬───────────────────────┘
```

**Key privacy guarantees at capture layer:**
- Monitoring OFF by default (`PAWS_MONITORING_ENABLED=0`)
- Exclusions evaluated BEFORE any pixel capture
- Idle periods: metadata only, zero pixel capture
- Screenshots never written to disk
- Capture region bounded to foreground window

### Layer 2: OCR (Text Extraction)

```
CapturedFrame (pixels in memory)
     │
     ▼
┌────────────────────────────────────────────┐
│  PaddleOCRRecognizer (ocr.py)              │
│  • Local inference, no network             │
│  • Downloads model on first run (cached)   │
└────────────────────┬───────────────────────┘
                     │
                     ▼
┌────────────────────────────────────────────┐
│  Credential Pattern Suppression            │
│  (OCRProcessor.process)                    │
│  Patterns suppressed (replaced with        │
│  "[SUPPRESSED]"):                          │
│  • password, passwd, pwd                   │
│  • api_key, apikey, api_secret             │
│  • jwt, bearer, token                      │
│  • github_pat, ghp_, gh_oauth_             │
│  • sk- (OpenAI-style keys)                 │
│  • Generic: key=value, secret=value        │
│  Result: OCRResult.suppressed_sensitive_content = True
└────────────────────┬───────────────────────┘
                     │
                     ▼
┌────────────────────────────────────────────┐
│  OCRResult                                 │
│  • text: str (suppressed if flagged)       │
│  • confidence: float [0,1]                 │
│  • suppressed_sensitive_content: bool      │
│  • Bounded to 200 chars for classification │
└────────────────────────────────────────────┘
```

**Key privacy guarantees at OCR layer:**
- PaddleOCR runs locally (no cloud API)
- Credential patterns suppressed before any downstream use
- Suppression flag preserved for audit
- OCR text bounded (200 chars) before classification

### Layer 3: Classification (Intelligence)

```
ActivityObservation (unclassified)
     │
     ▼
┌────────────────────────────────────────────┐
│  ActivityClassifier (classifier.py)        │
│  Model input (bounded):                    │
│  • application: ≤4000 chars                │
│  • window_title: ≤500 chars                │
│  • ocr_text: ≤200 chars (already suppressed)│
│  • timestamp, prior_category               │
│                                            │
│  NEVER sent to model:                      │
│  ✗ Screenshots                             │
│  ✗ Full OCR text                           │
│  ✗ File paths                              │
│  ✗ Commands                                │
│  ✗ Per-observation history                 │
└────────────────────┬───────────────────────┘
                     │
        ┌────────────┴────────────┐
        ▼                         ▼
┌───────────────┐         ┌───────────────┐
│ Rule-Based    │         │ Local AI      │
│ (always runs) │         │ (opt-in)      │
│ • Keyword/    │         │ • Ollama only │
│   pattern     │         │ • 127.0.0.1   │
│ • Heuristics  │         │ • JSON output │
│ • No network  │         │ • Memory      │
└───────────────┘         │   preflight   │
                          └───────────────┘
```

**Key privacy guarantees at classification layer:**
- Rule-based classification always runs (no network)
- Local AI opt-in (`PAWS_LOCAL_AI_ENABLED=0` default)
- Ollama only on `127.0.0.1:11434` (fixed, non-configurable)
- Model input strictly bounded and sanitized
- Memory preflight: `model_size + 1GB <= available RAM`
- Cache keyed on observation hash (no raw data in cache)

### Layer 4: Daily Summaries (Retention)

```
ClassifiedObservations (24h window)
     │
     ▼
┌────────────────────────────────────────────┐
│  SummaryPrompt.build() (summary.py)        │
│  Input to model (aggregates ONLY):         │
│  • Total active/idle seconds               │
│  • Category breakdown (counts + durations) │
│  • Productive/neutral/unproductive totals  │
│  • Work sessions count                     │
│  • Context switches count                  │
│  • Idle periods count                      │
│  • Distraction score                       │
│                                            │
│  NEVER sent to summary model:              │
│  ✗ Window titles                           │
│  ✗ OCR text (any)                          │
│  ✗ Per-observation records                 │
│  ✗ Application names                       │
└────────────────────┬───────────────────────┘
                     │
        ┌────────────┴────────────┐
        ▼                         ▼
┌───────────────┐         ┌───────────────┐
│ Local         │         │ Local AI      │
│ Aggregate     │         │ (opt-in)      │
│ (always)      │         │ • Same Ollama │
│ • JSON stats  │         │   constraints │
│ • No model    │         │ • Validates   │
└───────────────┘         │   recs:       │
                          │   max 5,      │
                          │   string only,│
                          │   bounded     │
                          └───────────────┘
```

**Key privacy guarantees at summary layer:**
- Model receives ONLY daily aggregates
- No per-observation data, no window titles, no OCR text
- Recommendations validated: max 5 items, strings only, length-bounded
- Local aggregate always stored; AI summary optional
- AI status recorded: `success` | `fallback` | `disabled` | `failed`

---

## Retention Policy (Enforced in Code)

| Data Type | Content | Retention | Deletion Trigger |
|-----------|---------|-----------|------------------|
| **Detailed Observations** | App, title, category, confidence, OCR text (suppressed), productivity signal, timestamps | 24 hours rolling | After daily summary committed for that day |
| **Daily Summaries** | Aggregates only (counts, durations, category breakdowns, productivity totals, work sessions, context switches, idle periods, distraction score, optional AI text + recommendations) | 40 days from generation | After 40 days |
| **Screenshots** | Never stored | N/A | N/A (memory only during poll) |
| **Embeddings/Vectors** | Never created | N/A | N/A |
| **Summary Jobs** | Queue metadata (day, status, attempts, error) | Until complete + 1 day | After completion |

**Implementation:** `RetentionManager.run()` in `paws_ai/monitoring/retention.py`
- Runs on monitoring daemon thread
- Detail deletion ONLY after summary transaction commits
- Failed summaries retry (max 3) then mark `failed` — details preserved
- User can trigger immediate cleanup via dashboard "Delete all data"

---

## User Controls

### Dashboard Privacy Section

| Control | Action |
|---------|--------|
| **Delete one day** | Removes observations + summary for selected day (confirmation required) |
| **Delete all data** | Removes ALL observations, summaries, jobs (confirmation required) |
| **Monitoring toggle** | Enable/disable capture pipeline (opt-in, off by default) |
| **Local AI toggle** | Enable/disable Ollama inference (opt-in, off by default) |
| **OCR classification toggle** | Allow/disallow OCR text for classification |

### Environment Variables (admin/configuration)

```bash
# Monitoring (opt-in)
PAWS_MONITORING_ENABLED=0              # Default OFF
PAWS_EXCLUDED_PROCESSES=               # Extend built-in exclusion list
PAWS_SENSITIVE_TITLE_TERMS=            # Extend built-in title filters

# Local AI (opt-in)
PAWS_LOCAL_AI_ENABLED=0                # Default OFF
PAWS_LOCAL_AI_OCR_ENABLED=1            # Allow OCR for classification
PAWS_LOCAL_AI_INSIGHTS_ENABLED=1       # Allow in-memory productivity signals
```

### Runtime Settings (Qt persisted)

- Pet behavior preferences
- Local AI model selection, interval, confidence threshold
- Hotkey bindings
- Movement parameters

---

## Network Boundaries

```
┌─────────────────────────────────────────────────────────────┐
│                    PAWS AI Process                           │
│  ┌─────────────────────────────────────────────────────┐    │
│  │  LocalAIProvider                                    │    │
│  │  • Base URL: http://127.0.0.1:11434 (HARDCODED)    │    │
│  │  • Endpoints: /api/tags, /api/chat, /api/delete    │    │
│  │  • Timeout: 30s                                     │    │
│  │  • No authentication, no headers, no proxies       │    │
│  └─────────────────────────────────────────────────────┘    │
│                              │                               │
│                              ▼                               │
│  ┌─────────────────────────────────────────────────────┐    │
│  │  Ollama Process (user-managed, separate)            │    │
│  │  • Binds to 127.0.0.1:11434 by default              │    │
│  │  • No external access unless user reconfigures      │    │
│  └─────────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────────┘
```

**Enforced in code (`paws_ai/intelligence/provider.py`):**
- `BASE_URL = "http://127.0.0.1:11434"` — constant, not configurable
- No environment variable override
- No fallback endpoints
- Request cancellation on pause/shutdown

---

## Logging & Observability

### Structured Logging (No Sensitive Data)

```python
# paws_ai/monitoring/diagnostics.py
def log_monitor_stage(
    logger: logging.Logger,
    stage: str,
    success: bool,
    *,
    error_category: str | None = None,
    observation_count: int | None = None,
    processing_duration_ms: float | None = None,
    # ... other contextual fields
) -> None:
    # Logs: stage, success, error_category, counts, durations
    # NEVER logs: window titles, OCR text, application names (in detail)
```

**Log content includes:**
- Stage names (e.g., `pipeline_poll`, `sqlite_persistence`, `retention_maintenance`)
- Success/failure
- Error category (exception type name)
- Observation counts
- Processing durations (ms)
- Queue depths, cache hit rates

**Log content EXCLUDES:**
- Window titles
- OCR text (suppressed or not)
- Full application names (only in aggregated counts)
- User-identifiable information

### Log Files

| File | Location | Rotation |
|------|----------|----------|
| Application log | `%LOCALAPPDATA%\PAWS AI\logs\paws_ai.log` | 10 MB × 5 files |
| Error log | `%LOCALAPPDATA%\PAWS AI\logs\paws_ai_errors.log` | 10 MB × 5 files |

---

## Threat Model & Mitigations

| Threat | Mitigation | Status |
|--------|------------|--------|
| **Screenshot exfiltration** | Never written to disk; memory-only during poll; released after OCR | ✅ Implemented |
| **OCR credential leakage** | Pattern suppression before any downstream use; suppression flag logged | ✅ Implemented |
| **Window title exposure** | Excluded before capture; not sent to summary model; bounded in classification | ✅ Implemented |
| **Cloud AI transmission** | Only Ollama on 127.0.0.1; no other provider code exists | ✅ Implemented |
| **Database theft** | Local SQLite in user AppData; no encryption (OS-level); user can delete anytime | ✅ Implemented |
| **Retention bypass** | Detail deletion gated on summary commit; failed summaries preserve details | ✅ Implemented |
| **Log injection** | Structured logging with explicit fields; no user-controlled format strings | ✅ Implemented |
| **Model prompt injection** | Bounded input fields; JSON schema validation; temperature 0.0; strict output parsing | ✅ Implemented |
| **Memory exhaustion** | Headroom check (model + 1GB); bounded queue (32); cache TTL (600s) | ✅ Implemented |
| **NVIDIA/cloud provider misuse** | No provider code exists; cloud-vs-local determination required before any implementation | ✅ Documented |

---

## Known Limitations (Honest Disclosure)

1. **Exclusion lists are best-effort** — Process names and title terms can be spoofed or missed
2. **OCR suppression is pattern-based** — Novel credential formats may not be caught
3. **Overlapping windows** — MSS captures desktop pixels within bounds; overlapping windows appear in capture
4. **No screenshot encryption in memory** — Pixels exist in RAM during poll cycle
5. **No database encryption** — Relies on OS file permissions (BitLocker recommended)
6. **Ollama is user-managed** — PAWS AI cannot enforce Ollama's binding address or authentication
7. **GPU memory not checked** — Headroom check uses system RAM; VRAM pressure possible on low-VRAM GPUs
8. **No formal security audit** — Code review only; no third-party penetration test

---

## Compliance Notes

- **GDPR:** Personal data minimized; user can delete all data anytime; no automated decision-making with legal effect
- **CCPA:** No sale of personal information; user controls data; deletion supported
- **HIPAA:** Not designed for PHI environments; exclusion lists include common medical apps but not exhaustive
- **SOC 2:** Not certified; logging and retention policies documented

---

## Configuration Checklist for Maximum Privacy

```bash
# .env for maximum privacy
PAWS_MONITORING_ENABLED=0           # Monitoring OFF
PAWS_LOCAL_AI_ENABLED=0             # Local AI OFF
PAWS_EXCLUDED_PROCESSES=chrome,firefox,edge,code,idea,pycharm,vscode  # Add your apps
PAWS_SENSITIVE_TITLE_TERMS=password,secret,token,key,credential,private,confidential
PAWS_DETAIL_RETENTION_HOURS=1       # Minimum detail retention (1 hour)
PAWS_SUMMARY_RETENTION_DAYS=1       # Minimum summary retention (1 day)
```

---

## Related Documents

- [SYSTEM_ARCHITECTURE.md](../architecture/SYSTEM_ARCHITECTURE.md) — Full system architecture
- [REPOSITORY_AUDIT.md](../architecture/REPOSITORY_AUDIT.md) — Codebase audit with privacy findings
- [SECURITY.md](../../SECURITY.md) — Security policy and reporting
- [README.md](../../README.md) — User-facing privacy documentation