# Security Policy

## Supported Versions

PAWS AI has not yet published a stable public release. Security fixes target the `main` branch.

## Reporting a Vulnerability

Please do **not** open a public issue for a security vulnerability. Report it privately through a GitHub private security advisory on [https://github.com/Kiransindagi/paws_ai](https://github.com/Kiransindagi/paws_ai) with:

- Affected module or feature
- Steps to reproduce
- Observed impact

We aim to acknowledge reports within 7 days.

## Areas of Particular Concern

- Any code path capturing the screen while monitoring is disabled.
- Any bypass of `AIProviderManager` privacy gates (`local_only_mode`, `cloud_consent_granted`, or silent local-to-cloud fallback).
- Any leakage of API keys or credentials into SQLite, `QSettings`, logs, exceptions, or UI error messages.
- Any transmission of screenshots, excluded-window content, or suppressed sensitive OCR text.
- Any regression in retention or deletion cascades that leaves orphaned observations or embeddings.
- Any bypass of pre-capture exclusions or OCR sensitive-content filtering.

Known limitations of the best-effort privacy filters and unencrypted local SQLite storage are documented in [docs/user-guide/privacy.md](docs/user-guide/privacy.md).
