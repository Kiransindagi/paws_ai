# Feature Status

Classification as of 2026-12-16, from reading source only. **No code has been
executed in this session**, so "verified" is not claimed for anything here.

Legend: Implemented+verified (executed evidence), Implemented-unverified
(code exists, not executed here), Partial, Missing, Blocked.

| # | Feature | Status | Evidence / gap |
| --- | --- | --- | --- |
| 1 | PySide6 desktop application | Implemented-unverified | `paws_ai/app.py`, `tray.py` |
| 2 | Autonomous desktop companion | Implemented-unverified | `behavior.py` (`BehaviorController`) |
| 3 | Behaviour states | Implemented-unverified | **12 states** in `PetBehavior` (idle, walking, jumping, thinking, curious, looking, sitting, eating, interacting, sleeping, excited, working). Brief said eight; the code exceeds it. |
| 4 | Draggable pet, shortcuts | Implemented-unverified | `pet_widget.py`, `hotkeys.py` |
| 5 | Three.js + Qt WebEngine rendering | Implemented-unverified | `rendering/renderer.py`, `rendering/web/` |
| 6 | GLB character integration | Implemented-unverified | `assets/pet/cat.glb`, 13 clips per README |
| 7 | Efficient rendering | Partial | 24 fps cap and pause-when-hidden are documented; **not measured** |
| 8 | Optional desktop monitoring | Implemented-unverified | `monitoring/`, disabled by default |
| 9 | Foreground-window capture | Implemented-unverified | `monitoring/windows.py`, `capture.py` |
| 10 | OCR and computer vision | Implemented-unverified | `ocr.py` (PaddleOCR), `vision.py` (OpenCV). PaddleOCR model download not tested. |
| 11 | Activity classification | Implemented-unverified | `intelligence/classifier.py`, rule-first |
| 12 | Local Ollama intelligence | Partial | `provider.py` implemented with mocks only. **Real inference NOT TESTED** (memory preflight failed in prior audit). |
| 13 | Structured observation processing | Implemented-unverified | `monitoring/models.py` |
| 14 | SQLite persistence | Implemented-unverified | `monitoring/database.py`, schema v2 with migration |
| 15 | Daily summaries | Implemented-unverified | `build_daily_summary` (local aggregate only) |
| 16 | Rolling memory management | Implemented-unverified | `retention.py` |
| 17 | 24-hour detail retention | Implemented-unverified | `DETAIL_RETENTION`; boundary test exists |
| 18 | 40-day summary retention | Implemented-unverified | `SUMMARY_RETENTION`; **test coverage unconfirmed** |
| 19 | Privacy / sensitive-data protection | Partial | Best-effort exclusions and OCR suppression. Substring title matching (see BUG_TRACKER, "Open — not yet investigated"). |
| 20 | Monitoring controls and exclusions | Implemented-unverified | tray, `exclusions.py` |
| 21 | User settings | Implemented-unverified | `pet_preferences*.py`, `settings_dialog.py`, `intelligence/settings*.py` |
| 22 | Performance optimization | Missing | No measurements taken |
| 23 | Automated testing | Implemented-unverified | 10 test modules in `tests/`; **not executed in this session** |
| 24 | Security validation | Partial | `docs/SECURITY_REVIEW.md` not yet written |
| 25 | Installation and packaging | Partial | README install steps only; no packaging, no INSTALLATION.md |
| 26 | Open-source documentation | Partial | README only |
| 27 | GitHub contribution infrastructure | Missing | No `.github/`, no CI workflow |
| 28 | v1.0.0 release preparation | Blocked | No LICENSE (owner decision); no git repo; tests not executed; asset license gaps (`docs/ASSET_LICENSES.md`) |

## Blockers

- **Execution:** Bash fails at the auto-mode classifier (HTTP 404 for
  `claude-sonnet-4-6`). No Python, Git, or Node has run in this session.
- **Owner decisions:** project license; whether to remove `monkey.glb`; whether
  candidate assets ship.

## Open bugs

See `docs/BUG_TRACKER.md`. BUG-001 is fixed in code but unverified. Substring
title matching in `exclusions.py` is open and not yet investigated.
