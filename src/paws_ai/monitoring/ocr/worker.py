"""Dedicated subprocess OCR worker using Windows-compatible ``spawn``.

Runs CPU-heavy PaddleOCR inference in an isolated child process so the CPython
GIL cannot starve the Qt GUI event loop (pet animation, dashboard, tray).
Frames stay strictly in RAM (optional proportional downscaling + fast PNG
encoding), queues are bounded with stale-frame dropping, and the worker exits
automatically if the parent process dies.
"""

from __future__ import annotations

import contextlib
import ctypes
import logging
import multiprocessing
import os
import queue
import sys
import threading
import time
import weakref
from collections.abc import Callable
from dataclasses import dataclass
from multiprocessing.context import SpawnContext, SpawnProcess
from multiprocessing.queues import Queue as MPQueue
from multiprocessing.synchronize import Event as MPEvent
from typing import Any, cast

import cv2
import numpy as np

from paws_ai.core.diagnostics import log_monitor_stage
from paws_ai.monitoring.models import CapturedFrame

logger = logging.getLogger(__name__)

_SYNCHRONIZE = 0x00100000
_WAIT_OBJECT_0 = 0x00000000
_WORKER_POLL_TIMEOUT_SECONDS = 0.15
_RESULT_POLL_INTERVAL_SECONDS = 0.05
_PNG_COMPRESSION_LEVEL = 1


@dataclass(frozen=True)
class OCRWorkerHealth:
    """Snapshot of the isolated OCR subprocess state and metrics."""

    state: str
    worker_pid: int | None
    queue_depth: int
    max_queue_size: int
    processed_count: int
    dropped_frames: int
    timeout_count: int
    crash_count: int
    restart_count: int
    engine_init_ms: float
    last_ocr_ms: float
    last_error_category: str


def prepare_ocr_frame(
    frame: CapturedFrame,
    max_dimension: int = 1280,
) -> tuple[bytes, int, int]:
    """Convert BGRA frame to a compact in-RAM PNG, downscaling large frames.

    Never writes image bytes to disk.
    """
    if max_dimension <= 0:
        raise ValueError("max_dimension must be greater than zero.")
    if frame.width <= 0 or frame.height <= 0:
        raise ValueError("Captured frame dimensions must be positive.")

    bgra = np.frombuffer(frame.bgra, dtype=np.uint8).reshape((frame.height, frame.width, 4))
    bgr = cv2.cvtColor(bgra, cv2.COLOR_BGRA2BGR)

    height, width = bgr.shape[:2]
    largest = max(width, height)
    if largest > max_dimension:
        scale = max_dimension / float(largest)
        new_width = max(1, round(width * scale))
        new_height = max(1, round(height * scale))
        bgr = cv2.resize(bgr, (new_width, new_height), interpolation=cv2.INTER_AREA)
    else:
        new_width, new_height = width, height

    ok, encoded = cv2.imencode(
        ".png",
        bgr,
        [int(cv2.IMWRITE_PNG_COMPRESSION), _PNG_COMPRESSION_LEVEL],
    )
    if not ok:
        raise RuntimeError("Could not encode OCR frame in memory.")
    return encoded.tobytes(), new_width, new_height


def _decode_png_to_rgb(png_bytes: bytes) -> np.ndarray:
    buffer = np.frombuffer(png_bytes, dtype=np.uint8)
    bgr = cv2.imdecode(buffer, cv2.IMREAD_COLOR)
    if bgr is None:
        raise RuntimeError("Could not decode OCR frame payload.")
    return cast(np.ndarray, cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))


def _create_paddle_recognizer() -> Callable[[np.ndarray], tuple[list[str], list[float]]]:
    """Initialize PaddleOCR once inside the worker subprocess."""
    from collections.abc import Iterable
    from numbers import Real

    from paddleocr import PaddleOCR

    from paws_ai.monitoring.ocr.processor import PaddleOCRRecognizer

    engine = PaddleOCR(
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
        engine="paddle",
        enable_mkldnn=False,
    )

    def _recognize_rgb(rgb_image: np.ndarray) -> tuple[list[str], list[float]]:
        results = engine.predict(input=rgb_image)
        lines: list[str] = []
        scores: list[float] = []
        for result in results:
            payload = PaddleOCRRecognizer._result_payload(result)
            raw_lines = payload.get("rec_texts", [])
            raw_scores = payload.get("rec_scores", [])
            if isinstance(raw_lines, Iterable) and not isinstance(raw_lines, (str, bytes)):
                lines.extend(
                    line.strip() for line in raw_lines if isinstance(line, str) and line.strip()
                )
            if isinstance(raw_scores, Iterable) and not isinstance(raw_scores, (str, bytes)):
                scores.extend(
                    min(1.0, max(0.0, float(score)))
                    for score in raw_scores
                    if isinstance(score, Real)
                )
        return lines, scores

    return _recognize_rgb


def _open_parent_handle(parent_pid: int) -> int | None:
    if sys.platform != "win32" or parent_pid <= 0:
        return None
    try:
        handle = ctypes.windll.kernel32.OpenProcess(_SYNCHRONIZE, False, int(parent_pid))
        return int(handle) if handle else None
    except (AttributeError, OSError, ValueError):
        return None


def _is_parent_alive(parent_pid: int, parent_handle: int | None) -> bool:
    if parent_pid <= 0:
        return True
    if sys.platform == "win32":
        if parent_handle is None:
            return os.getppid() == parent_pid
        try:
            result = ctypes.windll.kernel32.WaitForSingleObject(parent_handle, 0)
            return int(result) != _WAIT_OBJECT_0
        except (AttributeError, OSError, ValueError):
            return False
    return os.getppid() == parent_pid


def _close_parent_handle(parent_handle: int | None) -> None:
    if sys.platform != "win32" or parent_handle is None:
        return
    with contextlib.suppress(AttributeError, OSError, ValueError):
        ctypes.windll.kernel32.CloseHandle(parent_handle)


def _put_result_bounded(result_queue: MPQueue[Any], message: dict[str, Any]) -> None:
    """Enqueue a worker message without blocking if the result queue is full."""
    try:
        result_queue.put_nowait(message)
        return
    except queue.Full:
        pass
    with contextlib.suppress(queue.Empty, OSError, ValueError):
        result_queue.get_nowait()
    with contextlib.suppress(queue.Full, OSError, ValueError):
        result_queue.put_nowait(message)


def _ocr_worker_main(
    request_queue: MPQueue[Any],
    result_queue: MPQueue[Any],
    stop_event: MPEvent,
    parent_pid: int,
    recognizer_factory: Callable[[], Callable[[np.ndarray], tuple[list[str], list[float]]]],
) -> None:
    """Top-level Windows-spawned worker loop."""
    from paws_ai.core.windows_console import suppress_windows_console_popups

    suppress_windows_console_popups()
    os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
    parent_handle = _open_parent_handle(parent_pid)
    try:
        init_started = time.perf_counter()
        try:
            recognize_rgb = recognizer_factory()
        except ImportError as error:
            _put_result_bounded(
                result_queue,
                {
                    "type": "init_error",
                    "fatal": True,
                    "error_type": type(error).__name__,
                    "message": (
                        "Local OCR dependencies are missing; install requirements-monitoring.txt."
                    ),
                },
            )
            return
        except Exception as error:
            _put_result_bounded(
                result_queue,
                {
                    "type": "init_error",
                    "fatal": False,
                    "error_type": type(error).__name__,
                    "message": f"OCR engine initialization failed: {type(error).__name__}.",
                },
            )
            return

        engine_init_ms = (time.perf_counter() - init_started) * 1000.0
        _put_result_bounded(
            result_queue,
            {
                "type": "ready",
                "pid": os.getpid(),
                "engine_init_ms": engine_init_ms,
            },
        )

        while not stop_event.is_set() and _is_parent_alive(parent_pid, parent_handle):
            try:
                item = request_queue.get(timeout=_WORKER_POLL_TIMEOUT_SECONDS)
            except queue.Empty:
                continue
            except (EOFError, OSError, ValueError):
                break

            if item is None:
                break

            # Drain any newer queued frames so we always OCR the freshest frame.
            latest_item = item
            dropped_in_worker = 0
            shutdown_after = False
            while True:
                try:
                    newer = request_queue.get_nowait()
                except queue.Empty:
                    break
                except (EOFError, OSError, ValueError):
                    shutdown_after = True
                    break
                if newer is None:
                    shutdown_after = True
                    break
                latest_item = newer
                dropped_in_worker += 1

            if shutdown_after and stop_event.is_set():
                break

            request_id = int(latest_item["request_id"])
            png_bytes = latest_item["png_bytes"]
            started = time.perf_counter()
            try:
                rgb_image = _decode_png_to_rgb(png_bytes)
                lines, scores = recognize_rgb(rgb_image)
                processing_ms = (time.perf_counter() - started) * 1000.0
                _put_result_bounded(
                    result_queue,
                    {
                        "type": "result",
                        "request_id": request_id,
                        "lines": lines,
                        "scores": scores,
                        "processing_ms": processing_ms,
                        "dropped_in_worker": dropped_in_worker,
                    },
                )
            except Exception as error:
                processing_ms = (time.perf_counter() - started) * 1000.0
                _put_result_bounded(
                    result_queue,
                    {
                        "type": "error",
                        "request_id": request_id,
                        "error_type": type(error).__name__,
                        "processing_ms": processing_ms,
                        "dropped_in_worker": dropped_in_worker,
                    },
                )

            if shutdown_after:
                break
    finally:
        _close_parent_handle(parent_handle)


def _terminate_resources(
    process: SpawnProcess | None,
    stop_event: MPEvent | None,
    request_queue: MPQueue[Any] | None,
    result_queue: MPQueue[Any] | None,
    shutdown_timeout_seconds: float,
) -> None:
    """Best-effort shutdown helper safe for both close() and weakref.finalize()."""
    if stop_event is not None:
        with contextlib.suppress(OSError, ValueError):
            stop_event.set()

    if request_queue is not None:
        while True:
            try:
                request_queue.get_nowait()
            except (queue.Empty, EOFError, OSError, ValueError):
                break
        with contextlib.suppress(queue.Full, EOFError, OSError, ValueError):
            request_queue.put_nowait(None)

    if process is not None:
        with contextlib.suppress(AssertionError, OSError, ValueError):
            if process.is_alive():
                process.join(max(0.0, shutdown_timeout_seconds))
            if process.is_alive():
                process.terminate()
                process.join(2.0)
            if process.is_alive():
                process.kill()
                process.join(1.0)

    for mp_queue in (request_queue, result_queue):
        if mp_queue is None:
            continue
        with contextlib.suppress(OSError, ValueError):
            mp_queue.cancel_join_thread()
        with contextlib.suppress(OSError, ValueError):
            mp_queue.close()


class SubprocessOCRRecognizer:
    """Manage a dedicated spawn-based OCR worker process with bounded IPC."""

    def __init__(
        self,
        *,
        max_dimension: int = 1280,
        max_queue_size: int = 2,
        ocr_timeout_seconds: float = 45.0,
        startup_timeout_seconds: float = 90.0,
        shutdown_timeout_seconds: float = 3.0,
        max_restarts: int = 3,
        recognizer_factory: Callable[
            [], Callable[[np.ndarray], tuple[list[str], list[float]]]
        ] = _create_paddle_recognizer,
    ) -> None:
        if max_dimension <= 0:
            raise ValueError("max_dimension must be greater than zero.")
        if max_queue_size <= 0:
            raise ValueError("max_queue_size must be greater than zero.")
        if ocr_timeout_seconds <= 0:
            raise ValueError("ocr_timeout_seconds must be greater than zero.")
        if startup_timeout_seconds <= 0:
            raise ValueError("startup_timeout_seconds must be greater than zero.")
        if shutdown_timeout_seconds < 0:
            raise ValueError("shutdown_timeout_seconds cannot be negative.")
        if max_restarts < 0:
            raise ValueError("max_restarts cannot be negative.")

        self._max_dimension = max_dimension
        self._max_queue_size = max_queue_size
        self._ocr_timeout_seconds = ocr_timeout_seconds
        self._startup_timeout_seconds = startup_timeout_seconds
        self._shutdown_timeout_seconds = shutdown_timeout_seconds
        self._max_restarts = max_restarts
        self._recognizer_factory = recognizer_factory
        self._ctx: SpawnContext = multiprocessing.get_context("spawn")

        self._lock = threading.Lock()
        self._process: SpawnProcess | None = None
        self._request_queue: MPQueue[Any] | None = None
        self._result_queue: MPQueue[Any] | None = None
        self._stop_event: MPEvent | None = None
        self._finalizer: weakref.finalize[Any, Any] | None = None

        self._request_counter = 0
        self._worker_ready = False
        self._fatal_error: str | None = None
        self._state = "stopped"
        self._processed_count = 0
        self._dropped_frames = 0
        self._timeout_count = 0
        self._crash_count = 0
        self._restart_count = 0
        self._engine_init_ms = 0.0
        self._last_ocr_ms = 0.0
        self._last_error_category = "none"
        self._pending_in_flight = 0

    def start(self) -> None:
        """Start the OCR worker subprocess if it is not already running."""
        with self._lock:
            if self._fatal_error is not None:
                raise RuntimeError(self._fatal_error)
            if self._process is not None and self._process.is_alive():
                return
            self._spawn_locked()

    def _spawn_locked(self) -> None:
        self._cleanup_locked()
        request_queue: MPQueue[Any] = self._ctx.Queue(maxsize=self._max_queue_size)
        result_queue: MPQueue[Any] = self._ctx.Queue(maxsize=self._max_queue_size)
        stop_event: MPEvent = self._ctx.Event()
        process = self._ctx.Process(
            target=_ocr_worker_main,
            args=(
                request_queue,
                result_queue,
                stop_event,
                os.getpid(),
                self._recognizer_factory,
            ),
            name="PawsOCRWorker",
            daemon=True,
        )
        process.start()
        self._request_queue = request_queue
        self._result_queue = result_queue
        self._stop_event = stop_event
        self._process = process
        self._worker_ready = False
        self._pending_in_flight = 0
        self._state = "starting"
        self._finalizer = weakref.finalize(
            self,
            _terminate_resources,
            process,
            stop_event,
            request_queue,
            result_queue,
            self._shutdown_timeout_seconds,
        )
        log_monitor_stage(
            logger,
            "ocr_worker_start",
            True,
            observation_count=self._processed_count,
        )

    def _cleanup_locked(self) -> None:
        finalizer = self._finalizer
        self._finalizer = None
        if finalizer is not None:
            finalizer.detach()
        process = self._process
        stop_event = self._stop_event
        request_queue = self._request_queue
        result_queue = self._result_queue
        self._process = None
        self._stop_event = None
        self._request_queue = None
        self._result_queue = None
        self._worker_ready = False
        self._pending_in_flight = 0
        if any(x is not None for x in (process, stop_event, request_queue, result_queue)):
            _terminate_resources(
                process,
                stop_event,
                request_queue,
                result_queue,
                self._shutdown_timeout_seconds,
            )

    def _recycle_locked(self, *, reason: str) -> bool:
        """Stop the current worker and respawn if restart budget allows."""
        self._cleanup_locked()
        if self._restart_count >= self._max_restarts:
            self._state = "error"
            self._last_error_category = reason
            return False
        self._restart_count += 1
        self._spawn_locked()
        self._state = "degraded"
        self._last_error_category = reason
        return True

    def _enqueue_bounded_locked(self, payload: dict[str, Any]) -> int:
        assert self._request_queue is not None
        dropped = 0
        while True:
            try:
                self._request_queue.put_nowait(payload)
                return dropped
            except queue.Full:
                try:
                    self._request_queue.get_nowait()
                    dropped += 1
                except queue.Empty:
                    continue

    def submit_nonblocking(self, frame: CapturedFrame) -> int:
        """Encode and enqueue a frame with bounded backpressure without waiting."""
        png_bytes, _, _ = prepare_ocr_frame(frame, max_dimension=self._max_dimension)
        with self._lock:
            if self._fatal_error is not None:
                raise RuntimeError(self._fatal_error)
            if self._process is None or not self._process.is_alive():
                self._spawn_locked()
            self._request_counter += 1
            request_id = self._request_counter
            dropped = self._enqueue_bounded_locked(
                {"request_id": request_id, "png_bytes": png_bytes}
            )
            self._dropped_frames += dropped
            return request_id

    def recognize(self, frame: CapturedFrame) -> tuple[list[str], list[float]]:
        """Run OCR on a frame inside the isolated subprocess."""
        return self.recognize_cancellable(frame, cancelled=None)

    def recognize_cancellable(
        self,
        frame: CapturedFrame,
        cancelled: Callable[[], bool] | None = None,
    ) -> tuple[list[str], list[float]]:
        """Encode, enqueue, and await OCR results while honoring cancellation."""
        png_bytes, width, height = prepare_ocr_frame(
            frame,
            max_dimension=self._max_dimension,
        )
        with self._lock:
            if self._fatal_error is not None:
                raise RuntimeError(self._fatal_error)
            if self._process is None or not self._process.is_alive():
                self._spawn_locked()
            assert self._process is not None
            assert self._result_queue is not None
            self._request_counter += 1
            request_id = self._request_counter
            dropped = self._enqueue_bounded_locked(
                {"request_id": request_id, "png_bytes": png_bytes}
            )
            self._dropped_frames += dropped
            self._pending_in_flight = min(
                self._max_queue_size,
                self._pending_in_flight + 1,
            )
            was_ready = self._worker_ready
            if was_ready:
                self._state = "busy"
            process = self._process
            result_queue = self._result_queue

        if dropped > 0:
            log_monitor_stage(
                logger,
                "ocr_frame_dropped",
                True,
                error_category="backpressure",
                observation_count=dropped,
            )

        logger.debug(
            "ocr request=%d frame=%dx%d bytes=%d queue_dropped=%d",
            request_id,
            width,
            height,
            len(png_bytes),
            dropped,
        )

        wait_started = time.monotonic()
        timeout_budget = self._ocr_timeout_seconds if was_ready else self._startup_timeout_seconds
        deadline = wait_started + timeout_budget

        while True:
            if cancelled is not None and cancelled():
                with self._lock:
                    self._pending_in_flight = max(0, self._pending_in_flight - 1)
                    if self._worker_ready and self._state == "busy":
                        self._state = "ready"
                return [], []

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                with self._lock:
                    self._timeout_count += 1
                    self._pending_in_flight = max(0, self._pending_in_flight - 1)
                    self._last_error_category = "ocr_timeout"
                    restarted = self._recycle_locked(reason="ocr_timeout")
                log_monitor_stage(
                    logger,
                    "ocr_timeout",
                    False,
                    error_category="timeout_restarted" if restarted else "restart_limit",
                    processing_duration_ms=(time.monotonic() - wait_started) * 1000.0,
                )
                return [], []

            poll_timeout = min(_RESULT_POLL_INTERVAL_SECONDS, remaining)
            message: dict[str, Any] | None = None
            try:
                message = result_queue.get(timeout=poll_timeout)
            except queue.Empty:
                pass
            except (EOFError, OSError, ValueError):
                message = None

            if message is not None:
                outcome = self._handle_worker_message(message, request_id)
                if outcome == "ready":
                    # Reset timeout budget to steady-state OCR timeout now that engine is warm.
                    deadline = time.monotonic() + self._ocr_timeout_seconds
                    with self._lock:
                        self._state = "busy"
                    continue
                if isinstance(outcome, tuple):
                    return outcome
                continue

            if not process.is_alive():
                # Drain any terminal message emitted just before exit.
                while True:
                    try:
                        tail = result_queue.get_nowait()
                    except (queue.Empty, EOFError, OSError, ValueError):
                        break
                    outcome = self._handle_worker_message(tail, request_id)
                    if isinstance(outcome, tuple):
                        return outcome

                with self._lock:
                    self._crash_count += 1
                    self._pending_in_flight = max(0, self._pending_in_flight - 1)
                    self._last_error_category = "ocr_worker_crash"
                    restarted = self._recycle_locked(reason="ocr_worker_crash")
                log_monitor_stage(
                    logger,
                    "ocr_worker_crash",
                    False,
                    error_category="restarted" if restarted else "restart_limit",
                    processing_duration_ms=(time.monotonic() - wait_started) * 1000.0,
                )
                if not restarted:
                    raise RuntimeError("OCR worker crashed repeatedly.")
                return [], []

    def _handle_worker_message(
        self,
        message: dict[str, Any],
        expected_request_id: int,
    ) -> tuple[list[str], list[float]] | str | None:
        msg_type = message.get("type")
        if msg_type == "ready":
            init_ms = float(message.get("engine_init_ms", 0.0))
            with self._lock:
                self._worker_ready = True
                self._engine_init_ms = init_ms
                self._state = "ready"
                self._last_error_category = "none"
            log_monitor_stage(
                logger,
                "ocr_worker_ready",
                True,
                processing_duration_ms=init_ms,
            )
            return "ready"

        if msg_type == "init_error":
            fatal = bool(message.get("fatal", False))
            error_type = str(message.get("error_type", "RuntimeError"))
            error_message = str(message.get("message", "OCR worker initialization failed."))
            with self._lock:
                self._last_error_category = error_type
                self._state = "error"
                self._pending_in_flight = max(0, self._pending_in_flight - 1)
                if fatal:
                    self._fatal_error = error_message
                    self._cleanup_locked()
                else:
                    self._crash_count += 1
                    restarted = self._recycle_locked(reason=error_type)
                    if not restarted:
                        self._fatal_error = error_message
            log_monitor_stage(
                logger,
                "ocr_worker_init_error",
                False,
                error_category=error_type,
            )
            if fatal:
                raise RuntimeError(error_message)
            if self._fatal_error is not None:
                raise RuntimeError(self._fatal_error)
            return [], []

        if msg_type == "result":
            req_id = int(message.get("request_id", -1))
            dropped_in_worker = int(message.get("dropped_in_worker", 0))
            processing_ms = float(message.get("processing_ms", 0.0))
            with self._lock:
                if dropped_in_worker > 0:
                    self._dropped_frames += dropped_in_worker
                if req_id != expected_request_id:
                    return None
                self._processed_count += 1
                self._last_ocr_ms = processing_ms
                self._pending_in_flight = max(0, self._pending_in_flight - 1)
                self._state = "ready"
                self._last_error_category = "none"
            lines = [str(x) for x in message.get("lines", [])]
            scores = [float(x) for x in message.get("scores", [])]
            return lines, scores

        if msg_type == "error":
            req_id = int(message.get("request_id", -1))
            error_type = str(message.get("error_type", "RuntimeError"))
            dropped_in_worker = int(message.get("dropped_in_worker", 0))
            processing_ms = float(message.get("processing_ms", 0.0))
            with self._lock:
                if dropped_in_worker > 0:
                    self._dropped_frames += dropped_in_worker
                if req_id != expected_request_id:
                    return None
                self._last_ocr_ms = processing_ms
                self._pending_in_flight = max(0, self._pending_in_flight - 1)
                self._last_error_category = error_type
                self._state = "degraded"
            log_monitor_stage(
                logger,
                "ocr_worker_inference_error",
                False,
                error_category=error_type,
                processing_duration_ms=processing_ms,
            )
            return [], []

        return None

    def health_snapshot(self) -> OCRWorkerHealth:
        """Return a thread-safe snapshot of worker state and counters."""
        with self._lock:
            process = self._process
            alive = process is not None and process.is_alive()
            pid = process.pid if alive and process is not None else None
            state = self._state
            if not alive and state in {"starting", "ready", "busy", "degraded"}:
                state = "stopped"
            queue_depth = 0
            if self._request_queue is not None:
                try:
                    queue_depth = int(self._request_queue.qsize())
                except (NotImplementedError, OSError, ValueError):
                    queue_depth = self._pending_in_flight
            return OCRWorkerHealth(
                state=state,
                worker_pid=pid,
                queue_depth=queue_depth,
                max_queue_size=self._max_queue_size,
                processed_count=self._processed_count,
                dropped_frames=self._dropped_frames,
                timeout_count=self._timeout_count,
                crash_count=self._crash_count,
                restart_count=self._restart_count,
                engine_init_ms=self._engine_init_ms,
                last_ocr_ms=self._last_ocr_ms,
                last_error_category=self._last_error_category,
            )

    def close(self) -> None:
        """Idempotently shut down the OCR subprocess and close IPC queues."""
        with self._lock:
            had_process = self._process is not None
            self._cleanup_locked()
            self._state = "stopped"
        if had_process:
            log_monitor_stage(
                logger,
                "ocr_worker_stop",
                True,
                observation_count=self._processed_count,
            )
