import logging
from pathlib import Path

import pywintypes
import win32api
import win32con
import win32gui
import win32process

from paws_ai.monitoring.models import WindowContext

logger = logging.getLogger(__name__)

_LOCK_SCREEN_PROCESSES = frozenset(
    {"lockapp.exe", "logonui.exe", "logonwindows.exe", "scrnsave.scr"}
)


class WindowsForegroundWindowProvider:
    """Read foreground window metadata through Win32 without reading its contents."""

    def get_active_window(self) -> WindowContext | None:
        try:
            handle = win32gui.GetForegroundWindow()
            if not handle:
                return None
            title = win32gui.GetWindowText(handle) or ""
            _, process_id = win32process.GetWindowThreadProcessId(handle)
        except pywintypes.error:
            logger.debug("Foreground window metadata is temporarily unavailable.")
            return None

        process_name = self._process_name(process_id)
        try:
            left, top, right, bottom = win32gui.GetWindowRect(handle)
            bounds = (left, top, right, bottom)
        except pywintypes.error:
            bounds = None

        return WindowContext(
            application=process_name,
            process_name=process_name,
            window_title=title,
            bounds=bounds,
            is_locked=process_name.casefold() in _LOCK_SCREEN_PROCESSES,
        )

    @staticmethod
    def _process_name(process_id: int) -> str:
        process_handle = None
        try:
            process_handle = win32api.OpenProcess(
                win32con.PROCESS_QUERY_LIMITED_INFORMATION,
                False,
                process_id,
            )
            executable_path = win32process.GetModuleFileNameEx(process_handle, 0)
        except pywintypes.error:
            logger.debug("Could not read foreground process metadata.")
            return f"pid-{process_id}"
        finally:
            if process_handle is not None:
                win32api.CloseHandle(process_handle)
        return Path(executable_path).name or f"pid-{process_id}"
