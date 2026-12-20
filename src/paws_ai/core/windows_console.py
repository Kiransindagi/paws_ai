"""Suppress flashing console / Windows Terminal pop-ups from GUI subprocesses on Windows.

Third-party packages such as ``paddle``, ``paddlex``, and ``paddleocr`` invoke
``subprocess.Popen(...)`` without ``CREATE_NO_WINDOW``. When PAWS AI runs under
``pythonw.exe`` (no attached console) on Windows 11 with Windows Terminal set as
the default terminal host, each such call flashes a blank/transparent
``WindowsTerminal.exe`` window.
"""

from __future__ import annotations

import copy
import inspect
import subprocess
import sys
import threading
from typing import Any

_PATCH_LOCK = threading.Lock()
_PATCHED = False
_ORIG_POPEN_INIT: Any = None
_ORIG_POPEN_SIG: inspect.Signature | None = None


def apply_hidden_console_kwargs(kwargs: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of ``Popen`` arguments enforcing hidden console execution on Windows."""
    if sys.platform != "win32":
        return dict(kwargs)
    updated = dict(kwargs)
    creationflags = int(updated.get("creationflags", 0) or 0)
    create_new_console = int(getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
    if create_new_console and (creationflags & create_new_console):
        return updated
    create_no_window = int(getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if create_no_window:
        updated["creationflags"] = creationflags | create_no_window

    startupinfo_cls = getattr(subprocess, "STARTUPINFO", None)
    startf_useshowwindow = int(getattr(subprocess, "STARTF_USESHOWWINDOW", 0))
    sw_hide = int(getattr(subprocess, "SW_HIDE", 0))
    if startupinfo_cls is not None and startf_useshowwindow:
        existing_si = updated.get("startupinfo")
        si = startupinfo_cls() if existing_si is None else copy.copy(existing_si)
        si.dwFlags |= startf_useshowwindow
        si.wShowWindow = sw_hide
        updated["startupinfo"] = si
    return updated


def suppress_windows_console_popups() -> None:
    """Idempotently patch ``subprocess.Popen.__init__`` to hide child console windows."""
    global _PATCHED, _ORIG_POPEN_INIT, _ORIG_POPEN_SIG
    if sys.platform != "win32":
        return
    with _PATCH_LOCK:
        if _PATCHED:
            return
        orig_init = subprocess.Popen.__init__
        orig_sig = inspect.signature(orig_init)
        _ORIG_POPEN_INIT = orig_init
        _ORIG_POPEN_SIG = orig_sig

        def _hidden_popen_init(self: subprocess.Popen[Any], *args: Any, **kwargs: Any) -> None:
            bound = orig_sig.bind_partial(self, *args, **kwargs)
            patched_args = apply_hidden_console_kwargs(
                {
                    "creationflags": bound.arguments.get("creationflags", 0),
                    "startupinfo": bound.arguments.get("startupinfo"),
                }
            )
            if "creationflags" in patched_args:
                bound.arguments["creationflags"] = patched_args["creationflags"]
            if "startupinfo" in patched_args:
                bound.arguments["startupinfo"] = patched_args["startupinfo"]
            orig_init(*bound.args, **bound.kwargs)

        subprocess.Popen.__init__ = _hidden_popen_init  # type: ignore[method-assign]
        _PATCHED = True
