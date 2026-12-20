"""Friendly Windows application identity resolution and browser process helpers.

Maps raw executable names (such as ``msedge.exe`` or ``WindowsTerminal.exe``)
to readable application names while falling back cleanly to the process name
when metadata is unavailable or access is denied.
"""

from __future__ import annotations

import functools
import sys
from pathlib import Path

CHROMIUM_BROWSER_PROCESSES: frozenset[str] = frozenset(
    {
        "msedge.exe",
        "chrome.exe",
        "brave.exe",
        "opera.exe",
        "vivaldi.exe",
        "arc.exe",
        "chromium.exe",
    }
)

BROWSER_PROCESSES: frozenset[str] = CHROMIUM_BROWSER_PROCESSES | frozenset({"firefox.exe"})

KNOWN_APP_NAMES: dict[str, str] = {
    # Browsers
    "msedge.exe": "Microsoft Edge",
    "chrome.exe": "Google Chrome",
    "firefox.exe": "Mozilla Firefox",
    "brave.exe": "Brave",
    "opera.exe": "Opera",
    "vivaldi.exe": "Vivaldi",
    "arc.exe": "Arc",
    "chromium.exe": "Chromium",
    # Dev / IDEs / Terminals
    "code.exe": "Visual Studio Code",
    "code - insiders.exe": "Visual Studio Code",
    "antigravity ide.exe": "Antigravity IDE",
    "cursor.exe": "Cursor",
    "pycharm64.exe": "PyCharm",
    "pycharm.exe": "PyCharm",
    "idea64.exe": "IntelliJ IDEA",
    "devenv.exe": "Visual Studio",
    "zed.exe": "Zed",
    "sublime_text.exe": "Sublime Text",
    "webstorm64.exe": "WebStorm",
    "clion64.exe": "CLion",
    "windowsterminal.exe": "Windows Terminal",
    "wt.exe": "Windows Terminal",
    "pwsh.exe": "PowerShell",
    "powershell.exe": "PowerShell",
    "cmd.exe": "Command Prompt",
    # Productivity / Comms / Apps
    "winword.exe": "Microsoft Word",
    "excel.exe": "Microsoft Excel",
    "powerpnt.exe": "Microsoft PowerPoint",
    "outlook.exe": "Microsoft Outlook",
    "onenote.exe": "OneNote",
    "obsidian.exe": "Obsidian",
    "notion.exe": "Notion",
    "figma.exe": "Figma",
    "slack.exe": "Slack",
    "discord.exe": "Discord",
    "teams.exe": "Microsoft Teams",
    "ms-teams.exe": "Microsoft Teams",
    "zoom.exe": "Zoom",
    "explorer.exe": "File Explorer",
    "chatgpt.exe": "ChatGPT",
    "chatgpt classic.exe": "ChatGPT",
    "claude.exe": "Claude",
    "spotify.exe": "Spotify",
}


def is_browser_process(process_name: str) -> bool:
    """Return True if ``process_name`` is a known web browser executable."""
    return process_name.strip().casefold() in BROWSER_PROCESSES


def is_chromium_browser(process_name: str) -> bool:
    """Return True if ``process_name`` is a Chromium-based browser executable."""
    return process_name.strip().casefold() in CHROMIUM_BROWSER_PROCESSES


@functools.lru_cache(maxsize=256)
def _pe_friendly_name(executable_path: str) -> str:
    """Read PE version info (FileDescription / ProductName) safely on Windows."""
    if sys.platform != "win32" or not executable_path:
        return ""
    path = Path(executable_path)
    try:
        if not path.is_file():
            return ""
        import pywintypes
        import win32api

        try:
            lang, codepage = win32api.GetFileVersionInfo(str(path), r"\VarFileInfo\Translation")[0]
            for key in ("FileDescription", "ProductName"):
                str_info = rf"\StringFileInfo\{lang:04X}{codepage:04X}\{key}"
                value = win32api.GetFileVersionInfo(str(path), str_info)
                if isinstance(value, str):
                    cleaned = " ".join(value.split()).strip()
                    if cleaned:
                        return cleaned[:80]
        except (pywintypes.error, IndexError, TypeError, ValueError):
            return ""
    except (ImportError, OSError):
        return ""
    return ""


def resolve_application_identity(
    process_name: str,
    executable_path: str = "",
    window_title: str = "",
) -> str:
    """Resolve a human-readable application name from process metadata."""
    cleaned_proc = process_name.strip()
    proc_lower = cleaned_proc.casefold()
    if proc_lower in {"python.exe", "pythonw.exe"}:
        if window_title.strip().casefold().startswith("paws ai"):
            return "PAWS AI"
        return "Python"
    known = KNOWN_APP_NAMES.get(proc_lower)
    if known:
        return known
    if executable_path:
        pe_name = _pe_friendly_name(executable_path)
        if pe_name:
            return pe_name
    return cleaned_proc or "Unknown Application"
