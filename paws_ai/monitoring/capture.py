import logging
from collections.abc import Callable, Mapping, Sequence
from typing import Protocol

from paws_ai.monitoring.diagnostics import log_monitor_stage
from paws_ai.monitoring.models import CapturedFrame

logger = logging.getLogger(__name__)


class _MSSShot(Protocol):
    bgra: bytes
    width: int
    height: int


class _MSSSession(Protocol):
    monitors: Sequence[dict[str, int]]

    def grab(self, monitor: Mapping[str, int]) -> _MSSShot: ...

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
            session_factory = mss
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
        region = {
            "left": max(left, monitor["left"]),
            "top": max(top, monitor["top"]),
            "width": min(right, monitor["left"] + monitor["width"])
            - max(left, monitor["left"]),
            "height": min(bottom, monitor["top"] + monitor["height"])
            - max(top, monitor["top"]),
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
        monitors: Sequence[dict[str, int]],
        bounds: tuple[int, int, int, int] | None,
    ) -> dict[str, int]:
        if bounds is None:
            return monitors[0]

        left, top, right, bottom = bounds
        center_x = (left + right) // 2
        center_y = (top + bottom) // 2
        for monitor in monitors:
            monitor_right = monitor["left"] + monitor["width"]
            monitor_bottom = monitor["top"] + monitor["height"]
            if (
                monitor["left"] <= center_x < monitor_right
                and monitor["top"] <= center_y < monitor_bottom
            ):
                return monitor

        def intersection_area(monitor: dict[str, int]) -> int:
            width = max(
                0,
                min(right, monitor["left"] + monitor["width"])
                - max(left, monitor["left"]),
            )
            height = max(
                0,
                min(bottom, monitor["top"] + monitor["height"])
                - max(top, monitor["top"]),
            )
            return width * height

        return max(monitors, key=intersection_area)

    def close(self) -> None:
        self._session.close()
