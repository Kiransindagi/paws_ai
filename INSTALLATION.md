# Installation

PAWS AI targets Windows with Python 3.12 or newer.

## Core application

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m paws_ai
```

## Optional local monitoring

Monitoring is off by default. To enable it, install the extra dependencies:

```powershell
python -m pip install -r requirements-monitoring.txt
```

PaddleOCR downloads its local model on first use. Monitoring can be started
from the tray menu or with `PAWS_MONITORING_ENABLED=1`. See the README for the
full list of monitoring settings.

## Optional local AI (Ollama)

Install Ollama, then pull a model yourself, for example:

```powershell
ollama pull <model-name>
```

PAWS AI never downloads models automatically. It talks only to Ollama on
`127.0.0.1`.

## Renderer development (optional)

Only needed if you change the renderer. The checked-in bundle runs without
Node.js.

```powershell
npm ci --prefix paws_ai/rendering
npm run build --prefix paws_ai/rendering
```

## Verify the installation

```powershell
python -m compileall -q paws_ai tests
$env:QT_QPA_PLATFORM = "offscreen"
python -m unittest discover -s tests -v
```

Results from a specific run are recorded in `docs/TEST_REPORT.md`, not here.

## Troubleshooting

- **Pet does not appear:** check the tray icon and try `Ctrl+Alt+P`.
- **Shortcuts do not work:** another application may own the combination.
  Change `PAWS_HOTKEY_TOGGLE` or `PAWS_HOTKEY_QUIT`.
- **Monitoring cannot start:** confirm the monitoring requirements are
  installed and the system tray is available.
- **Local AI unavailable:** confirm Ollama is running on `127.0.0.1:11434`.
  PAWS AI reports the failure and keeps observations unclassified.
