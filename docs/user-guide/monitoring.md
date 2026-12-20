# Screen Monitoring & OCR

Local screen monitoring is **strictly opt-in** and disabled by default.

## How monitoring works

1. **Active window & idle check** — Win32 APIs detect idle time and foreground window metadata (`application`, `process_name`, `window_title`).
2. **Pre-capture privacy exclusion** — Lock screens, known password managers, and windows whose titles match sensitive keywords are skipped before capturing pixels.
3. **RAM-only screen capture** — `MSS` captures the foreground window region in memory only. Screenshots are never saved to disk.
4. **Screen-change detection** — `OpenCV` skips OCR when the screen has not changed significantly.
5. **Subprocess-isolated OCR** — Changed frames are downscaled in RAM (up to `1280×720` PNG) and sent over bounded queues (`max_queue_size=2`) to a dedicated Windows `spawn` worker process running PaddleOCR. The GUI and pet remain responsive regardless of OCR latency.
6. **OCR privacy filtering** — Extracted text matching sensitive keyword labels or credential/token formats (`JWT`, AWS/GitHub/API keys) is suppressed before persistence and never forwarded to AI providers or semantic memory.
7. **Classification & persistence** — Observations are persisted in SQLite (`WAL` mode) and classified asynchronously using deterministic rules first, with optional AI refinement when enabled and resources allow.
8. **Retention** — Detailed observations expire after **24 hours** (configurable) *only after* their day's summary has been committed. Daily summaries persist for **40 days** (configurable).

## Controls

- Enable or pause from the system tray menu, dashboard header, or **Privacy** page.
- Inspect worker PID, queue depth, dropped frames, OCR latency, errors, and crashes under **Privacy → System & Monitoring Diagnostics**.
