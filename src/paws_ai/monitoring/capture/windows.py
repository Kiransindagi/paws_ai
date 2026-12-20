from __future__ import annotations

import ctypes
import logging
import sys
from pathlib import Path
from typing import Protocol

import pywintypes
import win32api
import win32con
import win32gui
import win32process

from paws_ai.monitoring.capture.app_identity import (
    is_browser_process,
    resolve_application_identity,
)
from paws_ai.monitoring.models import WindowContext

logger = logging.getLogger(__name__)

_LOCK_SCREEN_PROCESSES = frozenset(
    {"lockapp.exe", "logonui.exe", "logonwindows.exe", "scrnsave.scr"}
)
_UWP_HOST_PROCESSES = frozenset({"applicationframehost.exe"})
_MAX_PATH_CHARS = 1024


class _DetectedBrowserTab(Protocol):
    @property
    def domain(self) -> str: ...
    @property
    def page_title(self) -> str: ...
    @property
    def url(self) -> str: ...
    @property
    def source(self) -> str: ...


class BrowserContextDetectorProtocol(Protocol):
    def detect(
        self,
        *,
        hwnd: int,
        process_name: str,
        window_title: str,
    ) -> _DetectedBrowserTab | None: ...


class WindowsForegroundWindowProvider:
    """Read foreground window metadata through Win32 without reading its contents."""

    def __init__(
        self,
        browser_detector: BrowserContextDetectorProtocol | None = None,
    ) -> None:
        self._browser_detector = browser_detector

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

        executable_path, process_name = self._process_path_and_name(process_id)

        # Unwrap UWP ApplicationFrameHost.exe to recover the real hosted app process.
        if process_name.casefold() in _UWP_HOST_PROCESSES:
            child_pid = self._find_uwp_child_pid(int(handle), int(process_id))
            if child_pid is not None:
                child_path, child_name = self._process_path_and_name(child_pid)
                if child_name and not child_name.startswith("pid-"):
                    process_id = child_pid
                    executable_path = child_path
                    process_name = child_name

        try:
            left, top, right, bottom = win32gui.GetWindowRect(handle)
            bounds: tuple[int, int, int, int] | None = (left, top, right, bottom)
        except pywintypes.error:
            bounds = None

        is_locked = process_name.casefold() in _LOCK_SCREEN_PROCESSES
        application = resolve_application_identity(process_name, executable_path, title)

        domain = ""
        page_title = ""
        url = ""
        browser_context_source = ""
        if (
            self._browser_detector is not None
            and not is_locked
            and is_browser_process(process_name)
        ):
            try:
                tab = self._browser_detector.detect(
                    hwnd=int(handle),
                    process_name=process_name,
                    window_title=title,
                )
            except Exception:
                logger.debug("Browser context detection failed safely.", exc_info=True)
                tab = None
            if tab is not None:
                domain = tab.domain
                page_title = tab.page_title
                url = tab.url
                browser_context_source = tab.source

        return WindowContext(
            application=application,
            process_name=process_name,
            window_title=title,
            bounds=bounds,
            is_locked=is_locked,
            process_id=int(process_id) if process_id else None,
            window_handle=int(handle),
            executable_path=executable_path,
            domain=domain,
            page_title=page_title,
            url=url,
            browser_context_source=browser_context_source,
        )

    @staticmethod
    def _find_uwp_child_pid(parent_hwnd: int, host_pid: int) -> int | None:
        child_pid: int | None = None

        def _enum_cb(child_hwnd: int, _extra: object) -> bool:
            nonlocal child_pid
            try:
                _, pid = win32process.GetWindowThreadProcessId(child_hwnd)
            except pywintypes.error:
                return True
            if pid and int(pid) != host_pid:
                child_pid = int(pid)
                return False
            return True

        try:
            win32gui.EnumChildWindows(parent_hwnd, _enum_cb, None)
        except pywintypes.error:
            return None
        return child_pid

    @staticmethod
    def _query_full_process_image_name(process_handle: object) -> str:
        """Fallback to kernel32.QueryFullProcessImageNameW for protected processes."""
        if sys.platform != "win32":
            return ""
        try:
            handle_val = int(process_handle)  # type: ignore[call-overload]
        except (TypeError, ValueError):
            return ""
        if not handle_val:
            return ""
        try:
            size = ctypes.c_ulong(_MAX_PATH_CHARS)
            buf = ctypes.create_unicode_buffer(_MAX_PATH_CHARS)
            ok = ctypes.windll.kernel32.QueryFullProcessImageNameW(
                ctypes.c_void_p(handle_val),
                0,
                buf,
                ctypes.byref(size),
            )
            return str(buf.value) if ok and size.value > 0 else ""
        except (AttributeError, OSError, ValueError):
            return ""

    @classmethod
    def _process_path_and_name(cls, process_id: int) -> tuple[str, str]:
        process_handle = None
        executable_path = ""
        try:
            process_handle = win32api.OpenProcess(
                win32con.PROCESS_QUERY_LIMITED_INFORMATION,
                False,
                process_id,
            )
            try:
                executable_path = win32process.GetModuleFileNameEx(process_handle, 0)
            except pywintypes.error:
                executable_path = cls._query_full_process_image_name(process_handle)
        except pywintypes.error:
            logger.debug("Could not read foreground process metadata.")
            return "", f"pid-{process_id}"
        finally:
            if process_handle is not None:
                win32api.CloseHandle(process_handle)
        if not executable_path:
            return "", f"pid-{process_id}"
        return executable_path, Path(executable_path).name or f"pid-{process_id}"

    @classmethod
    def _process_name(cls, process_id: int) -> str:
        _, name = cls._process_path_and_name(process_id)
        return name
