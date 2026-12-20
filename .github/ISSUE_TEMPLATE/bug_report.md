name: Bug Report
description: Report a bug or unexpected behavior in PAWS AI
title: "[Bug]: "
labels: ["bug"]
body:
  - type: markdown
    attributes:
      value: |
        Please do not include API keys, passwords, raw OCR text, screenshots of sensitive content, or personal databases.
  - type: textarea
    id: description
    attributes:
      label: Description
      description: What happened vs what you expected?
    validations:
      required: true
  - type: textarea
    id: steps
    attributes:
      label: Steps to Reproduce
      placeholder: |
        1. Launch paws-ai
        2. ...
    validations:
      required: true
  - type: input
    id: env
    attributes:
      label: Environment
      placeholder: "Windows 11, Python 3.12.x, RAM size, AI provider (none / ollama / ...)"
    validations:
      required: true
  - type: textarea
    id: logs
    attributes:
      label: Relevant Logs (Sanitized)
      description: Remove any private window titles or credentials before pasting.
      render: text
