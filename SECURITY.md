# Security Policy

## Supported versions

PAWS AI has not yet published a stable release. Security fixes target the
`main` branch.

## Reporting a vulnerability

Please do not open a public issue for a security problem. Report it privately
to the maintainer through a GitHub private security advisory on the project
repository. Include the affected file or feature, steps to reproduce, and the
impact you observed.

We aim to acknowledge reports within 7 days.

## Scope of particular concern

- Any path that captures the screen while monitoring is disabled.
- Any transmission of screenshots, OCR text, window titles or activity data
  off the machine.
- Ollama requests that leave loopback (`127.0.0.1`).
- Exclusion or sensitive-data filters that can be bypassed.
- Database or retention bugs that delete unsummarized observations.

Known limitations of the privacy filters are documented in the README. They are
best-effort and are not a guarantee against capturing sensitive content.
