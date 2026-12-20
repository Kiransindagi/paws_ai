"""Pure-ctypes Windows UI Automation reader for active Chromium browser URLs.

Uses ``ole32.dll`` / ``CUIAutomation`` directly with zero third-party packages.
Reads only the address bar Edit control of the active browser window, strips
query parameters and fragments via ``sanitize_url_and_domain``, and releases
every COM pointer safely.
"""

from __future__ import annotations

import collections
import contextlib
import ctypes
import logging
import sys
import threading
import time
from ctypes import wintypes

from paws_ai.monitoring.browser.models import sanitize_url_and_domain
from paws_ai.monitoring.capture.app_identity import is_chromium_browser

logger = logging.getLogger(__name__)

_COINIT_MULTITHREADED = 0x0
_S_OK = 0x0
_S_FALSE = 0x1
_RPC_E_CHANGED_MODE = -2147417850  # 0x80010106
_CLSCTX_INPROC_SERVER = 0x1

_CLSID_CUI_AUTOMATION = "{ff48dba4-60ef-4201-aa87-54103eef594e}"
_IID_IUI_AUTOMATION = "{30cbe57d-d9d0-452a-ab13-7ac5ac4825ee}"

_TREE_SCOPE_CHILDREN = 2
_UIA_EDIT_CONTROL_TYPE_ID = 50004
_UIA_VALUE_PATTERN_ID = 10002

# COM vtable slot indices from Windows SDK UIAutomationClient.h
# IUnknown: QueryInterface=0, AddRef=1, Release=2
_VTABLE_RELEASE = 2
# IUIAutomation (inherits IUnknown)
_IUIA_ELEMENT_FROM_HANDLE = 6
_IUIA_CREATE_TRUE_CONDITION = 21
# IUIAutomationElement (inherits IUnknown)
_IEL_FIND_ALL = 6
_IEL_GET_CURRENT_PATTERN = 16
_IEL_GET_CURRENT_CONTROL_TYPE = 21
_IEL_GET_CURRENT_NAME = 23
# IUIAutomationElementArray (inherits IUnknown)
_IARR_GET_LENGTH = 3
_IARR_GET_ELEMENT = 4
# IUIAutomationValuePattern (inherits IUnknown)
_IVAL_GET_CURRENT_VALUE = 4

# Control types whose subtrees are large web/data containers (Document, List,
# Table, Tree, DataGrid) so UIA never walks web page DOM content.
_SKIP_SUBTREE_CONTROL_TYPES = frozenset({50030, 50008, 50036, 50023, 50028})
_MAX_BFS_DEPTH = 6
_MAX_BFS_NODES = 120
_BFS_BUDGET_SECONDS = 0.25

_ADDRESS_BAR_NAME_HINTS = ("address", "search bar", "url", "location")


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


def _vtable_func(ptr: ctypes.c_void_p, index: int, restype: object, *argtypes: object) -> object:
    """Resolve a COM vtable slot function pointer bound to ``ptr``."""
    vtable_ptr = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    fn_addr = vtable_ptr[index]
    proto = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)  # type: ignore[arg-type]
    return proto(fn_addr)


def _release_com(ptr: ctypes.c_void_p | None) -> None:
    if ptr is None or not ptr.value:
        return
    try:
        release = _vtable_func(ptr, _VTABLE_RELEASE, ctypes.c_ulong)
        release(ptr)  # type: ignore[operator]
    except Exception:
        pass


def _bstr_to_str(bstr: ctypes.c_void_p) -> str:
    if not bstr.value:
        return ""
    try:
        value = ctypes.wstring_at(bstr.value)
        return value or ""
    finally:
        with contextlib.suppress(Exception):
            ctypes.oledll.oleaut32.SysFreeString(bstr)


class _UIAutomationSession:
    """Short-lived COM CUIAutomation session scoped to a single call."""

    def __init__(self) -> None:
        self._ole32 = ctypes.oledll.ole32
        self._should_uninit = False
        self._uia: ctypes.c_void_p | None = None

    def __enter__(self) -> _UIAutomationSession:
        try:
            hr = self._ole32.CoInitializeEx(None, _COINIT_MULTITHREADED)
            if hr in (_S_OK, _S_FALSE):
                self._should_uninit = True
        except OSError as error:
            if getattr(error, "winerror", None) != _RPC_E_CHANGED_MODE:
                raise
        clsid = _GUID()
        iid = _GUID()
        self._ole32.CLSIDFromString(_CLSID_CUI_AUTOMATION, ctypes.byref(clsid))
        self._ole32.IIDFromString(_IID_IUI_AUTOMATION, ctypes.byref(iid))
        uia_ptr = ctypes.c_void_p()
        hr = self._ole32.CoCreateInstance(
            ctypes.byref(clsid),
            None,
            _CLSCTX_INPROC_SERVER,
            ctypes.byref(iid),
            ctypes.byref(uia_ptr),
        )
        if hr != _S_OK or not uia_ptr.value:
            raise OSError(f"CoCreateInstance(CUIAutomation) failed: {hr:#x}")
        self._uia = uia_ptr
        return self

    def __exit__(self, *_exc: object) -> None:
        _release_com(self._uia)
        self._uia = None
        if self._should_uninit:
            with contextlib.suppress(Exception):
                self._ole32.CoUninitialize()
            self._should_uninit = False

    def read_address_bar_url(self, hwnd: int) -> str:
        assert self._uia is not None
        root = ctypes.c_void_p()
        true_cond = ctypes.c_void_p()
        queue: collections.deque[tuple[ctypes.c_void_p, int]] = collections.deque()
        try:
            elem_from_hwnd = _vtable_func(
                self._uia,
                _IUIA_ELEMENT_FROM_HANDLE,
                ctypes.c_long,
                wintypes.HWND,
                ctypes.POINTER(ctypes.c_void_p),
            )
            hr = elem_from_hwnd(self._uia, wintypes.HWND(hwnd), ctypes.byref(root))  # type: ignore[operator]
            if hr != _S_OK or not root.value:
                return ""

            create_true = _vtable_func(
                self._uia,
                _IUIA_CREATE_TRUE_CONDITION,
                ctypes.c_long,
                ctypes.POINTER(ctypes.c_void_p),
            )
            if (
                create_true(self._uia, ctypes.byref(true_cond)) != _S_OK  # type: ignore[operator]
                or not true_cond.value
            ):
                _release_com(root)
                return ""

            queue.append((root, 0))
            visited = 0
            enqueued = 1
            deadline = time.monotonic() + _BFS_BUDGET_SECONDS
            fallback_url = ""

            while queue and visited < _MAX_BFS_NODES:
                elem, depth = queue.popleft()
                visited += 1
                try:
                    control_type = self._element_control_type(elem)
                    if depth > 0 and control_type in _SKIP_SUBTREE_CONTROL_TYPES:
                        continue
                    if control_type == _UIA_EDIT_CONTROL_TYPE_ID:
                        name = self._element_name(elem).casefold()
                        is_address_bar = any(hint in name for hint in _ADDRESS_BAR_NAME_HINTS)
                        value = self._element_value(elem)
                        if value:
                            if is_address_bar:
                                return value
                            host, _ = sanitize_url_and_domain(value, include_url_path=False)
                            if not fallback_url and host:
                                fallback_url = value
                    if (
                        depth < _MAX_BFS_DEPTH
                        and enqueued < _MAX_BFS_NODES
                        and (depth == 0 or time.monotonic() < deadline)
                    ):
                        remaining = _MAX_BFS_NODES - enqueued
                        for child in self._direct_children(elem, true_cond, limit=remaining):
                            queue.append((child, depth + 1))
                            enqueued += 1
                finally:
                    _release_com(elem)
            return fallback_url
        finally:
            while queue:
                leftover, _ = queue.popleft()
                _release_com(leftover)
            _release_com(true_cond)

    @staticmethod
    def _direct_children(
        elem: ctypes.c_void_p,
        true_cond: ctypes.c_void_p,
        *,
        limit: int,
    ) -> list[ctypes.c_void_p]:
        if limit <= 0:
            return []
        arr = ctypes.c_void_p()
        children: list[ctypes.c_void_p] = []
        try:
            find_all = _vtable_func(
                elem,
                _IEL_FIND_ALL,
                ctypes.c_long,
                ctypes.c_int,
                ctypes.c_void_p,
                ctypes.POINTER(ctypes.c_void_p),
            )
            hr = find_all(elem, _TREE_SCOPE_CHILDREN, true_cond, ctypes.byref(arr))  # type: ignore[operator]
            if hr != _S_OK or not arr.value:
                return children

            get_length = _vtable_func(
                arr,
                _IARR_GET_LENGTH,
                ctypes.c_long,
                ctypes.POINTER(ctypes.c_int),
            )
            count = ctypes.c_int(0)
            if get_length(arr, ctypes.byref(count)) != _S_OK or count.value <= 0:  # type: ignore[operator]
                return children

            get_element = _vtable_func(
                arr,
                _IARR_GET_ELEMENT,
                ctypes.c_long,
                ctypes.c_int,
                ctypes.POINTER(ctypes.c_void_p),
            )
            for idx in range(min(int(count.value), limit)):
                child = ctypes.c_void_p()
                if get_element(arr, idx, ctypes.byref(child)) == _S_OK and child.value:  # type: ignore[operator]
                    children.append(child)
            return children
        finally:
            _release_com(arr)

    @staticmethod
    def _element_control_type(elem: ctypes.c_void_p) -> int:
        control_type = ctypes.c_int(0)
        get_control_type = _vtable_func(
            elem,
            _IEL_GET_CURRENT_CONTROL_TYPE,
            ctypes.c_long,
            ctypes.POINTER(ctypes.c_int),
        )
        if get_control_type(elem, ctypes.byref(control_type)) != _S_OK:  # type: ignore[operator]
            return 0
        return int(control_type.value)

    @staticmethod
    def _element_name(elem: ctypes.c_void_p) -> str:
        bstr = ctypes.c_void_p()
        get_name = _vtable_func(
            elem,
            _IEL_GET_CURRENT_NAME,
            ctypes.c_long,
            ctypes.POINTER(ctypes.c_void_p),
        )
        if get_name(elem, ctypes.byref(bstr)) != _S_OK:  # type: ignore[operator]
            return ""
        return _bstr_to_str(bstr)

    @staticmethod
    def _element_value(elem: ctypes.c_void_p) -> str:
        pattern = ctypes.c_void_p()
        try:
            get_pattern = _vtable_func(
                elem,
                _IEL_GET_CURRENT_PATTERN,
                ctypes.c_long,
                ctypes.c_int,
                ctypes.POINTER(ctypes.c_void_p),
            )
            if (
                get_pattern(elem, _UIA_VALUE_PATTERN_ID, ctypes.byref(pattern)) != _S_OK  # type: ignore[operator]
                or not pattern.value
            ):
                return ""
            bstr = ctypes.c_void_p()
            get_val = _vtable_func(
                pattern,
                _IVAL_GET_CURRENT_VALUE,
                ctypes.c_long,
                ctypes.POINTER(ctypes.c_void_p),
            )
            if get_val(pattern, ctypes.byref(bstr)) != _S_OK:  # type: ignore[operator]
                return ""
            return _bstr_to_str(bstr).strip()
        finally:
            _release_com(pattern)


class WindowsUIABrowserReader:
    """Safely read the active Chromium address bar URL via Windows UI Automation."""

    def __init__(self, *, cache_ttl_seconds: float = 4.0) -> None:
        self._cache_ttl_seconds = max(0.0, float(cache_ttl_seconds))
        self._lock = threading.Lock()
        self._cache_key: tuple[int, str] | None = None
        self._cache_url: str = ""
        self._cache_expires_at: float = 0.0

    @staticmethod
    def is_available() -> bool:
        """Return True if Windows UI Automation COM interface can be created."""
        if sys.platform != "win32":
            return False
        try:
            with _UIAutomationSession():
                return True
        except Exception:
            logger.debug("Windows UI Automation is unavailable.", exc_info=True)
            return False

    def read_active_url(
        self,
        hwnd: int,
        process_name: str,
        window_title: str = "",
        *,
        include_url_path: bool = False,
    ) -> tuple[str, str]:
        """Return sanitized ``(domain, url)`` from a Chromium window, or ``('', '')``."""
        if sys.platform != "win32" or not hwnd or not is_chromium_browser(process_name):
            return "", ""

        now = time.monotonic()
        key = (int(hwnd), window_title)
        with self._lock:
            if (
                self._cache_ttl_seconds > 0.0
                and self._cache_key == key
                and now < self._cache_expires_at
            ):
                return sanitize_url_and_domain(
                    self._cache_url,
                    include_url_path=include_url_path,
                )

        raw_url = ""
        try:
            with _UIAutomationSession() as session:
                raw_url = session.read_address_bar_url(int(hwnd))
        except Exception:
            logger.debug("UI Automation address bar read failed safely.", exc_info=True)
            raw_url = ""

        with self._lock:
            self._cache_key = key
            self._cache_url = raw_url
            self._cache_expires_at = now + self._cache_ttl_seconds

        if not raw_url:
            return "", ""
        return sanitize_url_and_domain(raw_url, include_url_path=include_url_path)
