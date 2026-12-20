import hashlib

import cv2
import numpy as np

from paws_ai.monitoring.models import CapturedFrame


class OpenCVScreenChangeDetector:
    """Compare downscaled grayscale frames and retain only a small RAM baseline."""

    def __init__(
        self,
        change_ratio_threshold: float = 0.015,
        pixel_difference_threshold: int = 24,
        scale: float = 0.25,
    ) -> None:
        if not 0.0 < change_ratio_threshold <= 1.0:
            raise ValueError("The screen change ratio must be between zero and one.")
        if not 0 <= pixel_difference_threshold <= 255:
            raise ValueError("The pixel difference threshold must be between zero and 255.")
        if not 0.0 < scale <= 1.0:
            raise ValueError("The frame scale must be greater than zero and at most one.")
        self._change_ratio_threshold = change_ratio_threshold
        self._pixel_difference_threshold = pixel_difference_threshold
        self._scale = scale
        self._baseline: np.ndarray | None = None
        self._fingerprint: bytes | None = None

    def has_significant_change(self, frame: CapturedFrame) -> bool:
        pixels = np.frombuffer(frame.bgra, dtype=np.uint8).reshape(
            (frame.height, frame.width, 4)
        )
        grayscale = cv2.cvtColor(pixels, cv2.COLOR_BGRA2GRAY)
        width = max(1, round(frame.width * self._scale))
        height = max(1, round(frame.height * self._scale))
        reduced = cv2.resize(
            grayscale,
            (width, height),
            interpolation=cv2.INTER_AREA,
        )
        fingerprint = hashlib.blake2b(reduced.tobytes(), digest_size=16).digest()

        if self._baseline is None or self._baseline.shape != reduced.shape:
            self._store_baseline(reduced, fingerprint)
            return True
        if fingerprint == self._fingerprint:
            return False

        difference = cv2.absdiff(self._baseline, reduced)
        _, changed_pixels = cv2.threshold(
            difference,
            self._pixel_difference_threshold,
            255,
            cv2.THRESH_BINARY,
        )
        changed_ratio = cv2.countNonZero(changed_pixels) / changed_pixels.size
        if changed_ratio < self._change_ratio_threshold:
            return False

        self._store_baseline(reduced, fingerprint)
        return True

    def _store_baseline(self, frame: np.ndarray, fingerprint: bytes) -> None:
        self._baseline = frame.copy()
        self._fingerprint = fingerprint

    def reset(self) -> None:
        self._baseline = None
        self._fingerprint = None
