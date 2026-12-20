import math


class CaptureScheduler:
    """Adapt capture intervals to screen changes and input-idle state."""

    def __init__(
        self,
        base_interval_seconds: float = 5.0,
        max_interval_seconds: float = 60.0,
        idle_interval_seconds: float = 60.0,
    ) -> None:
        if not math.isfinite(base_interval_seconds) or base_interval_seconds <= 0:
            raise ValueError("The base capture interval must be positive and finite.")
        if (
            not math.isfinite(max_interval_seconds)
            or max_interval_seconds < base_interval_seconds
        ):
            raise ValueError("The maximum interval must be at least the base interval.")
        if (
            not math.isfinite(idle_interval_seconds)
            or idle_interval_seconds < base_interval_seconds
        ):
            raise ValueError("The idle interval must be at least the base interval.")
        self._base_interval = base_interval_seconds
        self._max_interval = max_interval_seconds
        self._idle_interval = idle_interval_seconds
        self._unchanged_samples = 0
        self._next_interval = base_interval_seconds

    @property
    def next_interval_seconds(self) -> float:
        return self._next_interval

    def record_result(self, screen_changed: bool, user_idle: bool) -> float:
        if user_idle:
            self._unchanged_samples = 0
            self._next_interval = self._idle_interval
        elif screen_changed:
            self._unchanged_samples = 0
            self._next_interval = self._base_interval
        else:
            self._unchanged_samples += 1
            multiplier = 2 ** min(self._unchanged_samples, 30)
            self._next_interval = min(
                self._base_interval * multiplier,
                self._max_interval,
            )
        return self._next_interval
