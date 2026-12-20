# Installation Guide

PAWS AI targets **Windows 10/11** with **Python 3.12 or newer**.

## Prerequisites

- [Python 3.12+](https://www.python.org/downloads/windows/) (check *Add Python to PATH* during setup)
- [Git](https://git-scm.com/download/win)
- Optional: [Ollama](https://ollama.com/), [LM Studio](https://lmstudio.ai/), or a `llama.cpp` server for local AI inference
- Optional: [Node.js](https://nodejs.org/) (only required if you edit the Three.js pet renderer)

## 1. Clone the repository

```powershell
git clone https://github.com/Kiransindagi/paws_ai.git
cd paws_ai
```

## 2. Create and activate a virtual environment

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

## 3. Install PAWS AI

### Core application (3D pet, dashboard, deterministic analytics, cloud & local HTTP provider adapters)

```powershell
python -m pip install -e .
```

### With optional local screen monitoring & OCR

Adds `mss`, `opencv-contrib-python`, `paddlepaddle`, `paddleocr`, and `pywin32`:

```powershell
python -m pip install -e ".[monitoring]"
```

### With development & test tools

Adds `pytest`, `pytest-qt`, `ruff`, `mypy`, and `types-setuptools`:

```powershell
python -m pip install -e ".[monitoring,dev]"
```

> Equivalent requirements files (`requirements.txt` and `requirements-monitoring.txt`) are also provided for environments that prefer `pip install -r`.

## 4. Launch PAWS AI

```powershell
paws-ai
```

Or run via module:

```powershell
python -m paws_ai
```

## 5. Verify your installation

```powershell
python -m pip check
$env:QT_QPA_PLATFORM = "offscreen"
pytest -q -m "not requires_ollama"
Remove-Item Env:QT_QPA_PLATFORM
```

## Optional environment configuration

Copy `.env.example` to `.env` only if you want to override defaults via environment variables:

```powershell
Copy-Item .env.example .env
```

Never commit `.env` or API keys. Store cloud API keys inside **Windows Credential Manager** via the AI Provider Settings dialog.
