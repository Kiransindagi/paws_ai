## Summary

<!-- Describe what this PR changes and why. -->

## Checklist

- [ ] Privacy gates (`local_only_mode`, `cloud_consent_granted`, opt-in monitoring & memory) are preserved.
- [ ] No API keys, credentials, `.env`, raw OCR, or user databases are included.
- [ ] Tests added or updated for behavior changes.
- [ ] Relevant documentation updated.

## Test Results

Report passed, skipped, and failed counts separately (never count skipped tests as passed):

- Offline Python tests (`pytest -m "not requires_ollama"`):
- JS renderer tests (`node --test src\paws_ai\pet\rendering\test\*.test.js`):
- Ruff (`ruff check src tests`):
- MyPy (`mypy src/paws_ai`):
