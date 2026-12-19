# Test Report

Last updated: 2026-12-16.

**No tests have been executed in this session.** The Bash tool is blocked by an
auto-mode classifier error (HTTP 404 for `claude-sonnet-4-6`), and no PowerShell
tool is available. Nothing below is marked passed.

## Pending executions

| Check | Command | Status |
| --- | --- | --- |
| New regression test | `python -m unittest tests.test_activity_store -v` | **Not run** |
| Full suite | `$env:QT_QPA_PLATFORM="offscreen"; python -m unittest discover -s tests -v` | **Not run** |
| Compilation | `python -m compileall -q paws_ai tests` | **Not run** |
| Dependency consistency | `python -m pip check` | **Not run** |
| Renderer tests | `npm test --prefix paws_ai/rendering` | **Not run** |

## Historical claims (not re-verified)

The Phase 4 audit (`docs/phase4-architecture-audit.md`) reports 111 passing Python
tests and five passing renderer tests. Those results came from a previous session
and have not been reproduced here.

## Added tests (unexecuted)

- `tests/test_activity_store.py::test_failed_summary_does_not_schedule_immediate_maintenance`
  Checks that an unsummarized observation is kept and the next maintenance run is
  more than 60 s away. Known limitation: compares against local midnight, so it
  depends on the machine's time zone.
