# Privacy & Security

PAWS AI is designed as a **local-first** desktop companion. Privacy controls are enforced in code rather than left to UI checkboxes alone.

## Defaults

| Control | Default |
| --- | --- |
| Local screen monitoring | **Off** (opt-in, requires confirmation and visible tray icon) |
| Local AI classification & summaries | **Off** (opt-in) |
| Local-only AI mode | **On** (blocks all cloud providers) |
| Cloud data consent | **Off** (required in addition to disabling local-only mode) |
| Silent local-to-cloud fallback | **Off** |
| Semantic memory | **Off** (opt-in) |

## What stays on your device

- **Screenshots:** kept in RAM only and never written to disk.
- **Database:** stored locally at `%LOCALAPPDATA%\PAWS AI\activity.sqlite3` (`WAL` mode, override via `PAWS_ACTIVITY_DATABASE`).
- **Detailed observations:** include best-effort filtered OCR text in SQLite for up to **24 hours** and are deleted only after their day's summary is committed.
- **Daily summaries:** aggregate durations, analytics, and optional recommendations retained for **40 days**.
- **Semantic memory (when enabled):** derived summaries and compact `float32` vectors only — never raw OCR text or screenshots.
- **API keys:** stored in **Windows Credential Manager** (DPAPI), never in SQLite or `QSettings`, never echoed in the UI or logs.

## What can be sent to an AI provider

- **When using a local provider (Ollama, LM Studio, llama.cpp):** requests stay on your configured local endpoint (loopback by default).
- **When using an explicitly consented cloud provider:** only bounded derived metadata (aggregate durations, category totals, optional historical summary abstracts when semantic memory is enabled) is transmitted. Screenshots, raw OCR text from suppressed frames, and excluded windows are never sent.

## Known limitations

- MSS captures desktop pixels inside the foreground window's bounding rectangle rather than an isolated HWND surface, so overlapping windows may appear in an in-RAM capture.
- Sensitive process lists, title substring filters, and OCR credential regexes are **best-effort** and cannot guarantee detection of every private application or secret. Do not enable monitoring in environments where that risk is unacceptable.
- Detailed observations containing non-suppressed OCR text are stored unencrypted in SQLite for up to 24 hours. Full-disk encryption (for example BitLocker) is recommended.
- See [SECURITY.md](../../SECURITY.md) for vulnerability reporting.
