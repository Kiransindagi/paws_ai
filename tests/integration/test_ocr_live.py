"""Live PaddleOCR subprocess responsiveness test.

Separated from mocked unit/integration tests. Skips cleanly when PaddleOCR or
its cached local models are unavailable in the current environment.
"""

from __future__ import annotations

import os
import threading
import time
import unittest
from pathlib import Path

import cv2
import numpy as np

from paws_ai.monitoring.models import CapturedFrame
from paws_ai.monitoring.ocr.worker import SubprocessOCRRecognizer

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _cached_models_present() -> bool:
    model_dir = Path.home() / ".paddlex" / "official_models"
    if not model_dir.exists():
        return False
    det_yml = model_dir / "PP-OCRv6_medium_det" / "inference.yml"
    rec_yml = model_dir / "PP-OCRv6_medium_rec" / "inference.yml"
    try:
        return det_yml.is_file() and rec_yml.is_file() and os.access(det_yml, os.R_OK)
    except OSError:
        return False


def _desktop_code_frame(width: int = 1600, height: int = 900) -> CapturedFrame:
    img = np.full((height, width, 3), 255, dtype=np.uint8)
    for row in range(0, height - 40, 40):
        cv2.putText(
            img,
            f"line {row}: def main(): print('hello world')",
            (10, row + 30),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.8,
            (0, 0, 0),
            2,
        )
    bgra = cv2.cvtColor(img, cv2.COLOR_BGR2BGRA)
    return CapturedFrame(bgra=bgra.tobytes(), width=width, height=height, left=0, top=0)


class LiveSubprocessPaddleOCRTests(unittest.TestCase):
    def test_live_paddleocr_subprocess_keeps_qt_gui_responsive(self) -> None:
        if not _cached_models_present():
            self.skipTest("Cached PaddleOCR models are not accessible in this environment.")
        try:
            import paddleocr  # noqa: F401
        except ImportError:
            self.skipTest("paddleocr is not installed.")

        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication([])
        recognizer = SubprocessOCRRecognizer(
            max_dimension=1280,
            startup_timeout_seconds=120.0,
            ocr_timeout_seconds=90.0,
        )
        frame = _desktop_code_frame(1600, 900)
        done = threading.Event()
        holder: dict[str, object] = {}

        def _worker() -> None:
            try:
                t0 = time.perf_counter()
                cold_lines, cold_scores = recognizer.recognize(frame)
                cold_s = time.perf_counter() - t0
                t1 = time.perf_counter()
                warm_lines, warm_scores = recognizer.recognize(frame)
                warm_s = time.perf_counter() - t1
                holder["cold"] = (cold_lines, cold_scores, cold_s)
                holder["warm"] = (warm_lines, warm_scores, warm_s)
                holder["health"] = recognizer.health_snapshot()
            except Exception as error:  # noqa: BLE001
                holder["error"] = error
            finally:
                done.set()

        ticks: list[float] = []
        timer = QTimer()
        timer.setInterval(16)
        timer.timeout.connect(lambda: ticks.append(time.perf_counter()))
        timer.start()

        thread = threading.Thread(target=_worker, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 240.0
            while not done.is_set() and time.monotonic() < deadline:
                app.processEvents()
                time.sleep(0.005)
        finally:
            timer.stop()
            process = recognizer._process
            recognizer.close()

        self.assertTrue(done.is_set(), "Live OCR subprocess test timed out.")
        self.assertNotIn("error", holder, f"Live OCR error: {holder.get('error')}")
        if process is not None:
            self.assertFalse(process.is_alive())

        cold_lines, cold_scores, cold_s = holder["cold"]  # type: ignore[misc]
        warm_lines, warm_scores, warm_s = holder["warm"]  # type: ignore[misc]
        self.assertGreater(len(cold_lines), 0)
        self.assertGreater(len(warm_lines), 0)
        self.assertGreater(sum(cold_scores) / len(cold_scores), 0.8)
        self.assertGreater(sum(warm_scores) / len(warm_scores), 0.8)

        gaps_ms = [(b - a) * 1000.0 for a, b in zip(ticks, ticks[1:], strict=False)]
        max_gap_ms = max(gaps_ms) if gaps_ms else 0.0
        stalls_250 = sum(1 for g in gaps_ms if g > 250.0)
        print(
            f"\nLIVE_OCR_BENCH cold_s={cold_s:.2f} warm_s={warm_s:.2f} "
            f"cold_lines={len(cold_lines)} warm_lines={len(warm_lines)} "
            f"cold_conf={sum(cold_scores) / len(cold_scores):.3f} "
            f"warm_conf={sum(warm_scores) / len(warm_scores):.3f} "
            f"max_qt_gap_ms={max_gap_ms:.1f} stalls_over_250ms={stalls_250}"
        )
        self.assertLess(max_gap_ms, 250.0)


if __name__ == "__main__":
    unittest.main()
