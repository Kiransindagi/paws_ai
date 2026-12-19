# Bug Tracker

## Open — implemented, unverified

### BUG-001 (P1): Maintenance loop spins when a daily summary keeps failing
- **Root cause:** `ActivityStore.next_maintenance_deadline` counted the oldest
  observation of any day, including days whose summary never completed. Once
  that observation passed 24 h, the deadline was in the past, so
  `RetentionManager.seconds_until_next_run` returned 0.1 s and the scheduler in
  `monitoring/service.py` re-ran retention roughly every 100 ms.
- **Fix:** the observation deadline now joins `summary_jobs` and considers only
  days with `status = 'completed'`, which are the only rows deletion can touch.
  File: `paws_ai/monitoring/database.py`.
- **Regression test:** `tests/test_activity_store.py::test_failed_summary_does_not_schedule_immediate_maintenance`.
- **Verification:** not executed (see `docs/TEST_REPORT.md`).

## Review questions (not confirmed as defects)

- **Q-001 (privacy review):** `paws_ai/app.py` calls `monitoring.start_background()`
  unconditionally, and `ActivityMonitoringController._run` initializes the SQLite
  store and runs retention maintenance even when monitoring is disabled. This
  creates the database file at launch with monitoring off. It does not capture
  the screen or write observations. Needs a decision: is database creation at
  startup acceptable, or should it wait for the first opt-in? Whether retention
  should run while disabled also needs confirming. Not changed.
- **Q-002:** `ActivityMonitoringController.set_enabled` raises `RuntimeError`
  on non-Windows when enabling. Not yet checked: whether any tray or hotkey path
  can reach it on other platforms (`tray.py` not read). Verify before relying on it.

## Open — not yet investigated

- **BUG-002 (P3):** sensitive title terms are substring matches (`exclusions.py`),
  so common words such as `login` or `vault` can exclude ordinary windows. A
  usability issue, not a privacy bypass.
- **BUG-003 (P1, release blocker):** `monkey.glb` and `monkey_idle.png` have no
  license provenance (see `docs/ASSET_LICENSES.md`).
