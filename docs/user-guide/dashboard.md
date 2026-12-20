# Dashboard Guide

PAWS AI includes a modular, light/dark-themed desktop dashboard backed by asynchronous `QThreadPool` workers so database reads never block the UI.

## Navigation

Use the floating left navigation rail to switch between six views:

1. **Overview** — Today's productivity summary card, metric tiles (`Active`, `Productive`, `Summary`, `Monitoring`), top applications, category breakdown, 7-day capsule-pill productivity trend (dashed placeholders explicitly mark missing days), live focus session card (no OCR text), grounded key insights, interactive monthly calendar, and daily goals list.
   - At desktop widths (`>= 1280×800`), Overview renders a 3-column layout.
   - At compact widths (`1024×680`), the calendar and daily goals cards reflow cleanly below the main grid with zero horizontal clipping.
2. **Activity** — Category distribution, daily active time bars, chronological activity timeline (`Time`, `Application`, `Category`, `Duration`, `Confidence` — raw OCR text is never shown), and per-application productive/neutral/unproductive breakdown.
3. **AI Insights** — Current AI provider status, grounded insights labeled with their origin badge (`Measured`, `Deterministic`, `Memory`, or `AI`), and stored daily summary recommendations.
4. **Memory** — Stored daily summaries table (with confirmed per-day deletion) and opt-in **Semantic Memory** controls (enable/disable toggle, storage size, active embedding provider/model, derived summary inspector, single-memory delete, and Clear All).
5. **Pet Studio** — Personality, autonomous roaming, cursor interaction, and sleep preferences plus quick visibility toggle.
6. **Privacy** — Opt-in local monitoring toggle, AI classification toggle & provider settings launcher, retention policy controls, collapsed **System & Monitoring Diagnostics** accordion, confirmed **Delete All Local Data**, and the **About PAWS AI** card.

## Daily Goals

Daily goals and your daily focus target (`15–720` minutes) persist via Qt `QSettings`, keeping user-authored plans separate from the SQLite activity database.

## Themes

Toggle between **Light** (default) and **Dark** themes at any time from the header capsule.
