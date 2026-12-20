from collections.abc import Callable, Sequence


class WindowsIdleDetector:
    """Measure time since the last keyboard or mouse input using Win32 tick counts."""

    def __init__(
        self,
        last_input_provider: Callable[[], object] | None = None,
        tick_count_provider: Callable[[], int] | None = None,
    ) -> None:
        if last_input_provider is None or tick_count_provider is None:
            try:
                import win32api
            except ImportError as error:
                raise RuntimeError(
                    "Idle detection requires PyWin32 on Windows."
                ) from error
            last_input_provider = last_input_provider or win32api.GetLastInputInfo
            tick_count_provider = tick_count_provider or win32api.GetTickCount
        self._last_input_provider = last_input_provider
        self._tick_count_provider = tick_count_provider

    def idle_seconds(self) -> float:
        last_input = self._last_input_provider()
        if isinstance(last_input, int) and not isinstance(last_input, bool):
            last_input_tick = last_input
        elif (
            isinstance(last_input, Sequence)
            and not isinstance(last_input, (str, bytes))
            and last_input
        ):
            first = last_input[0]
            if not isinstance(first, int) or isinstance(first, bool):
                raise RuntimeError("PyWin32 returned an unreadable last-input value.")
            last_input_tick = first
        else:
            raw_tick = getattr(last_input, "dwTime", None)
            if not isinstance(raw_tick, int) or isinstance(raw_tick, bool):
                raise RuntimeError("PyWin32 returned an unreadable last-input value.")
            last_input_tick = raw_tick

        current_tick = self._tick_count_provider()
        elapsed_ms = (current_tick - last_input_tick) & 0xFFFFFFFF
        return elapsed_ms / 1000.0
