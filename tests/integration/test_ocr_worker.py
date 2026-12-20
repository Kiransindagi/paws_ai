"""Integration tests for the isolated spawn-based OCR worker subprocess."""

from __future__ import annotations

import os
import tempfile
import threading
import time
import unittest
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from paws_ai.core.config import Settings
from paws_ai.monitoring.models import CapturedFrame, MonitoringHealth, WindowContext
from paws_ai.monitoring.ocr.processor import OCRProcessor
from paws_ai.monitoring.ocr.worker import (
    SubprocessOCRRecognizer,
    prepare_ocr_frame,
)
from paws_ai.monitoring.pipeline import ActivityPipeline
from paws_ai.monitoring.privacy.exclusions import ExclusionPolicy
from paws_ai.monitoring.scheduler import CaptureScheduler
from paws_ai.monitoring.service import ActivityMonitoringController
from paws_ai.storage.database import ActivityStore

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _make_frame(width: int = 320, height: int = 120, shade: int = 240) -> CapturedFrame:
    arr = np.full((height, width, 4), shade, dtype=np.uint8)
    arr[:, :, 3] = 255
    return CapturedFrame(bgra=arr.tobytes(), width=width, height=height, left=0, top=0)


# Top-level picklable worker factories for Windows spawn.


def _counting_factory():
    state = {"init_count": 1, "pid": os.getpid(), "calls": 0}

    def _recognize(_rgb: np.ndarray) -> tuple[list[str], list[float]]:
        state["calls"] += 1
        return [f"pid={state['pid']} init={state['init_count']} call={state['calls']}"], [0.97]

    return _recognize


def _crash_once_marker_factory(marker_path: str):
    path = Path(marker_path)

    def _recognize(_rgb: np.ndarray) -> tuple[list[str], list[float]]:
        if not path.exists():
            path.write_text("crashed", encoding="utf-8")
            os._exit(1)
        return [f"recovered pid={os.getpid()}"], [0.95]

    return _recognize


def _always_crash_factory():
    def _recognize(_rgb: np.ndarray) -> tuple[list[str], list[float]]:
        os._exit(2)

    return _recognize


def _slow_then_fast_factory(marker_path: str):
    path = Path(marker_path)

    def _recognize(_rgb: np.ndarray) -> tuple[list[str], list[float]]:
        if not path.exists():
            path.write_text("slept", encoding="utf-8")
            time.sleep(5.0)
        return ["fast_ok"], [0.99]

    return _recognize


def _shade_echo_factory():
    def _recognize(rgb: np.ndarray) -> tuple[list[str], list[float]]:
        time.sleep(0.15)
        shade = int(rgb[0, 0, 0])
        return [f"shade={shade}"], [0.9]

    return _recognize


def _cpu_burn_factory():
    def _recognize(_rgb: np.ndarray) -> tuple[list[str], list[float]]:
        # Deliberate CPU-bound loop that would starve the GIL if in-process.
        total = 0
        for i in range(4_000_000):
            total += i & 7
        return [f"burn={total}"], [0.91]

    return _recognize


def _sleep_forever_factory():
    def _recognize(_rgb: np.ndarray) -> tuple[list[str], list[float]]:
        time.sleep(30.0)
        return ["late"], [0.5]

    return _recognize


def _make_crash_once_factory(marker_path: str):
    import functools

    return functools.partial(_crash_once_marker_factory, marker_path)


def _make_slow_then_fast_factory(marker_path: str):
    import functools

    return functools.partial(_slow_then_fast_factory, marker_path)


class _StaticWindowProvider:
    def get_active_window(self) -> WindowContext:
        return WindowContext(
            application="Code.exe",
            process_name="Code.exe",
            window_title="worker.py - Visual Studio Code",
            bounds=(0, 0, 320, 120),
        )


class _ZeroIdleDetector:
    def idle_seconds(self) -> float:
        return 0.0


class _StaticCapture:
    def __init__(self, frame: CapturedFrame) -> None:
        self._frame = frame

    def capture(self, _bounds) -> CapturedFrame:
        return self._frame

    def close(self) -> None:
        pass


class _AlwaysChangedDetector:
    def has_significant_change(self, _frame: CapturedFrame) -> bool:
        return True

    def reset(self) -> None:
        pass


class OCRWorkerSubprocessTests(unittest.TestCase):
    def test_worker_startup_initializes_once_in_child_process(self) -> None:
        recognizer = SubprocessOCRRecognizer(
            recognizer_factory=_counting_factory,
            startup_timeout_seconds=10.0,
            ocr_timeout_seconds=10.0,
        )
        try:
            lines1, scores1 = recognizer.recognize(_make_frame())
            lines2, scores2 = recognizer.recognize(_make_frame())
            health = recognizer.health_snapshot()
        finally:
            recognizer.close()

        self.assertEqual(scores1, [0.97])
        self.assertEqual(scores2, [0.97])
        self.assertIn("init=1 call=1", lines1[0])
        self.assertIn("init=1 call=2", lines2[0])
        self.assertNotIn(f"pid={os.getpid()}", lines1[0])
        self.assertEqual(health.processed_count, 2)
        self.assertEqual(health.state, "ready")
        self.assertIsNotNone(health.worker_pid)
        self.assertNotEqual(health.worker_pid, os.getpid())

    def test_worker_shutdown_is_clean_and_idempotent(self) -> None:
        recognizer = SubprocessOCRRecognizer(
            recognizer_factory=_counting_factory,
            startup_timeout_seconds=10.0,
            ocr_timeout_seconds=10.0,
        )
        recognizer.recognize(_make_frame())
        process = recognizer._process
        self.assertIsNotNone(process)
        assert process is not None
        self.assertTrue(process.is_alive())

        recognizer.close()
        recognizer.close()

        self.assertFalse(process.is_alive())
        health = recognizer.health_snapshot()
        self.assertEqual(health.state, "stopped")
        self.assertIsNone(health.worker_pid)

    def test_worker_crash_recovery_restarts_and_succeeds(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            marker = str(Path(directory) / "crashed.flag")
            recognizer = SubprocessOCRRecognizer(
                recognizer_factory=_make_crash_once_factory(marker),
                startup_timeout_seconds=10.0,
                ocr_timeout_seconds=10.0,
                max_restarts=2,
            )
            try:
                first_lines, _ = recognizer.recognize(_make_frame())
                self.assertEqual(first_lines, [])
                second_lines, second_scores = recognizer.recognize(_make_frame())
                health = recognizer.health_snapshot()
            finally:
                recognizer.close()

            self.assertEqual(second_scores, [0.95])
            self.assertTrue(second_lines[0].startswith("recovered pid="))
            self.assertGreaterEqual(health.crash_count, 1)
            self.assertGreaterEqual(health.restart_count, 1)

    def test_worker_repeated_crashes_exhaust_restart_budget(self) -> None:
        recognizer = SubprocessOCRRecognizer(
            recognizer_factory=_always_crash_factory,
            startup_timeout_seconds=10.0,
            ocr_timeout_seconds=10.0,
            max_restarts=1,
        )
        try:
            lines, _ = recognizer.recognize(_make_frame())
            self.assertEqual(lines, [])
            with self.assertRaises(RuntimeError):
                recognizer.recognize(_make_frame())
        finally:
            recognizer.close()

    def test_ocr_timeout_recycles_worker_and_recovers(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            marker = str(Path(directory) / "slept.flag")
            recognizer = SubprocessOCRRecognizer(
                recognizer_factory=_make_slow_then_fast_factory(marker),
                startup_timeout_seconds=10.0,
                ocr_timeout_seconds=0.5,
                shutdown_timeout_seconds=0.5,
                max_restarts=2,
            )
            try:
                # Warm up the worker cleanly by hitting timeout on the first slow call.
                started = time.monotonic()
                first_lines, _ = recognizer.recognize(_make_frame())
                elapsed = time.monotonic() - started
                self.assertEqual(first_lines, [])
                self.assertLess(elapsed, 4.0)

                second_lines, second_scores = recognizer.recognize(_make_frame())
                health = recognizer.health_snapshot()
            finally:
                recognizer.close()

            self.assertEqual(second_lines, ["fast_ok"])
            self.assertEqual(second_scores, [0.99])
            self.assertGreaterEqual(health.timeout_count, 1)
            self.assertGreaterEqual(health.restart_count, 1)

    def test_bounded_queue_drops_stale_frames(self) -> None:
        recognizer = SubprocessOCRRecognizer(
            recognizer_factory=_shade_echo_factory,
            max_queue_size=2,
            startup_timeout_seconds=10.0,
            ocr_timeout_seconds=10.0,
        )
        try:
            # Ensure worker is alive before flooding the bounded queue.
            recognizer.recognize(_make_frame(shade=10))
            for shade in (20, 30, 40, 50, 60):
                recognizer.submit_nonblocking(_make_frame(shade=shade))
            lines, _ = recognizer.recognize(_make_frame(shade=200))
            health = recognizer.health_snapshot()
        finally:
            recognizer.close()

        self.assertEqual(lines, ["shade=200"])
        self.assertGreater(health.dropped_frames, 0)
        self.assertLessEqual(health.queue_depth, 2)

    def test_prepare_ocr_frame_resizes_in_ram_without_disk_writes(self) -> None:
        big = _make_frame(width=2560, height=1440, shade=180)
        png_bytes, new_w, new_h = prepare_ocr_frame(big, max_dimension=1280)
        self.assertEqual((new_w, new_h), (1280, 720))
        self.assertTrue(png_bytes.startswith(b"\x89PNG"))
        self.assertLess(len(png_bytes), len(big.bgra))

    def test_pipeline_remains_operational_after_ocr_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            marker = str(Path(directory) / "pipe_sleep.flag")
            recognizer = SubprocessOCRRecognizer(
                recognizer_factory=_make_slow_then_fast_factory(marker),
                startup_timeout_seconds=10.0,
                ocr_timeout_seconds=0.5,
                shutdown_timeout_seconds=0.5,
                max_restarts=2,
            )
            pipeline = ActivityPipeline(
                window_provider=_StaticWindowProvider(),
                idle_detector=_ZeroIdleDetector(),
                capture=_StaticCapture(_make_frame()),
                change_detector=_AlwaysChangedDetector(),
                ocr=OCRProcessor(recognizer),
                exclusion_policy=ExclusionPolicy(),
                scheduler=CaptureScheduler(5.0, 60.0, 60.0),
                now=lambda: datetime(2026, 12, 20, 10, 0, tzinfo=UTC),
            )
            try:
                first = pipeline.poll()
                second = pipeline.poll()
            finally:
                pipeline.close()

            self.assertIsNotNone(first.observation)
            self.assertIsNotNone(second.observation)
            assert second.observation is not None
            self.assertEqual(second.observation.ocr_text, "fast_ok")
            self.assertGreaterEqual(pipeline.last_ocr_ms, 0.0)

    def test_monitoring_controller_enable_disable_cycles_and_health_signals(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "activity.sqlite3"
            seen_pids: list[int] = []
            health_events: list[MonitoringHealth] = []

            def factory(_settings: Settings) -> ActivityPipeline:
                return ActivityPipeline(
                    window_provider=_StaticWindowProvider(),
                    idle_detector=_ZeroIdleDetector(),
                    capture=_StaticCapture(_make_frame()),
                    change_detector=_AlwaysChangedDetector(),
                    ocr=OCRProcessor(
                        SubprocessOCRRecognizer(
                            recognizer_factory=_counting_factory,
                            startup_timeout_seconds=10.0,
                            ocr_timeout_seconds=10.0,
                        )
                    ),
                    exclusion_policy=ExclusionPolicy(),
                    scheduler=CaptureScheduler(0.1, 1.0, 1.0),
                )

            controller = ActivityMonitoringController(
                Settings(activity_database_path=database_path),
                pipeline_factory=factory,
            )
            controller.status_changed.connect(health_events.append)
            store = ActivityStore(database_path)
            store.initialize()
            try:
                for _cycle in range(2):
                    started = time.monotonic()
                    controller.set_enabled(True)
                    self.assertLess(time.monotonic() - started, 0.2)

                    deadline = time.monotonic() + 10.0
                    target = store.observation_count() + 1
                    while store.observation_count() < target and time.monotonic() < deadline:
                        time.sleep(0.05)
                    self.assertGreaterEqual(store.observation_count(), target)
                    snap = controller.health_snapshot()
                    if snap.ocr_worker_pid is not None:
                        seen_pids.append(snap.ocr_worker_pid)

                    controller.set_enabled(False)
                    time.sleep(0.25)

                saved_count = store.observation_count()
            finally:
                controller.shutdown(timeout_seconds=5.0)

            self.assertGreaterEqual(saved_count, 2)
            self.assertFalse(controller.is_enabled)
            self.assertEqual(controller.health_snapshot().ocr_worker_state, "stopped")
            self.assertTrue(any(h.state == "initializing" for h in health_events))
            self.assertTrue(all(pid != os.getpid() for pid in seen_pids))

    def test_qt_gui_remains_responsive_during_cpu_heavy_ocr(self) -> None:
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication([])
        recognizer = SubprocessOCRRecognizer(
            recognizer_factory=_cpu_burn_factory,
            startup_timeout_seconds=10.0,
            ocr_timeout_seconds=15.0,
        )
        # Warm up first so timing reflects steady-state CPU inference.
        recognizer.recognize(_make_frame())

        done = threading.Event()
        result_holder: list[tuple[list[str], list[float]]] = []

        def run_ocr() -> None:
            try:
                result_holder.append(recognizer.recognize(_make_frame()))
            finally:
                done.set()

        ticks: list[float] = []
        timer = QTimer()
        timer.setInterval(16)
        timer.timeout.connect(lambda: ticks.append(time.perf_counter()))
        timer.start()

        worker_thread = threading.Thread(target=run_ocr, daemon=True)
        worker_thread.start()
        try:
            deadline = time.monotonic() + 15.0
            while not done.is_set() and time.monotonic() < deadline:
                app.processEvents()
                time.sleep(0.005)
        finally:
            timer.stop()
            recognizer.close()

        self.assertTrue(done.is_set())
        self.assertEqual(len(result_holder), 1)
        self.assertTrue(result_holder[0][0][0].startswith("burn="))
        gaps_ms = [(b - a) * 1000.0 for a, b in zip(ticks, ticks[1:], strict=False)]
        self.assertGreaterEqual(len(gaps_ms), 3)
        self.assertLess(max(gaps_ms), 250.0)

    def test_shutdown_cancels_active_worker_cleanly(self) -> None:
        recognizer = SubprocessOCRRecognizer(
            recognizer_factory=_sleep_forever_factory,
            startup_timeout_seconds=10.0,
            ocr_timeout_seconds=30.0,
            shutdown_timeout_seconds=0.5,
        )
        started_ev = threading.Event()
        cancelled = threading.Event()

        def run_blocking() -> None:
            started_ev.set()
            recognizer.recognize_cancellable(_make_frame(), cancelled=cancelled.is_set)

        thread = threading.Thread(target=run_blocking, daemon=True)
        thread.start()
        self.assertTrue(started_ev.wait(timeout=2.0))
        # Give subprocess time to spawn.
        time.sleep(0.4)
        process = recognizer._process
        cancelled.set()
        thread.join(timeout=2.0)
        shutdown_started = time.monotonic()
        recognizer.close()
        shutdown_elapsed = time.monotonic() - shutdown_started

        self.assertFalse(thread.is_alive())
        self.assertLess(shutdown_elapsed, 4.0)
        if process is not None:
            self.assertFalse(process.is_alive())


if __name__ == "__main__":
    unittest.main()
