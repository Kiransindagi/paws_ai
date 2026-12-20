import logging
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Protocol, cast

from paws_ai.core.diagnostics import log_monitor_stage
from paws_ai.monitoring.models import CapturedFrame

logger = logging.getLogger(__name__)


class _MSSShot(Protocol):
    bgra: bytes
    width: int
    height: int


class _MSSSession(Protocol):
    @property
    def monitors(self) -> Sequence[Mapping[str, Any]]: ...

    def grab(self, monitor: dict[str, int], /) -> _MSSShot: ...

    def close(self) -> None: ...


class MSSScreenCapture:
    """Capture only the foreground window, in RAM."""

    def __init__(
        self,
        session_factory: Callable[[], _MSSSession] | None = None,
    ) -> None:
        if session_factory is None:
            try:
                from mss import mss
            except ImportError as error:
                raise RuntimeError(
                    "Screen capture dependencies are missing; install "
                    "requirements-monitoring.txt."
                ) from error
            self._session: _MSSSession = cast(_MSSSession, mss())
        else:
            self._session = session_factory()

    def capture(
        self,
        window_bounds: tuple[int, int, int, int] | None,
    ) -> CapturedFrame | None:
        monitors = self._session.monitors[1:]
        if not monitors:
            log_monitor_stage(
                logger,
                "mss_capture",
                False,
                error_category="no_monitors",
            )
            return None
        if window_bounds is None:
            log_monitor_stage(
                logger,
                "mss_capture",
                False,
                error_category="bounds_unavailable",
            )
            return None

        monitor = self._select_monitor(monitors, window_bounds)
        left, top, right, bottom = window_bounds
        mon_left = int(monitor["left"])
        mon_top = int(monitor["top"])
        mon_width = int(monitor["width"])
        mon_height = int(monitor["height"])
        region = {
            "left": max(left, mon_left),
            "top": max(top, mon_top),
            "width": min(right, mon_left + mon_width) - max(left, mon_left),
            "height": min(bottom, mon_top + mon_height) - max(top, mon_top),
        }
        if region["width"] <= 0 or region["height"] <= 0:
            log_monitor_stage(
                logger,
                "mss_capture",
                False,
                error_category="empty_intersection",
            )
            return None

        screenshot = self._session.grab(region)
        return CapturedFrame(
            bgra=bytes(screenshot.bgra),
            width=screenshot.width,
            height=screenshot.height,
            left=region["left"],
            top=region["top"],
        )

    @staticmethod
    def _select_monitor(
        monitors: Sequence[Mapping[str, Any]],
        bounds: tuple[int, int, int, int] | None,
    ) -> Mapping[str, Any]:
        if bounds is None:
            return monitors[0]

        left, top, right, bottom = bounds
        center_x = (left + right) // 2
        center_y = (top + bottom) // 2
        for monitor in monitors:
            mon_left = int(monitor["left"])
            mon_top = int(monitor["top"])
            monitor_right = mon_left + int(monitor["width"])
            monitor_bottom = mon_top + int(monitor["height"])
            if mon_left <= center_x < monitor_right and mon_top <= center_y < monitor_bottom:
                return monitor

        def intersection_area(monitor: Mapping[str, Any]) -> int:
            mon_left = int(monitor["left"])
            mon_top = int(monitor["top"])
            width = max(
                0,
                min(right, mon_left + int(monitor["width"])) - max(left, mon_left),
            )
            height = max(
                0,
                min(bottom, mon_top + int(monitor["height"])) - max(top, mon_top),
            )
            return width * height

        return max(monitors, key=intersection_area)

    def close(self) -> None:
        self._session.close()
