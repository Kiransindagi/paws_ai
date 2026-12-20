import sys
import types
import unittest
from datetime import UTC, datetime
from unittest.mock import patch

import numpy as np

from paws_ai.monitoring.capture.screen import MSSScreenCapture
from paws_ai.monitoring.privacy.exclusions import ExclusionPolicy
from paws_ai.monitoring.capture.idle import WindowsIdleDetector
from paws_ai.monitoring.models import (
    CapturedFrame,
    OCRResult,
    WindowContext,
)
from paws_ai.monitoring.ocr.processor import OCRProcessor, PaddleOCRRecognizer
from paws_ai.monitoring.pipeline import ActivityPipeline
from paws_ai.monitoring.scheduler import CaptureScheduler
from paws_ai.monitoring.capture.vision import OpenCVScreenChangeDetector
from paws_ai.monitoring.capture.windows import WindowsForegroundWindowProvider


class _FakeRecognizer:
    def __init__(self, lines: list[str], scores: list[float] | None = None) -> None:
        self.lines = lines
        self.scores = scores or []
        self.closed = False

    def recognize(self, frame: CapturedFrame) -> tuple[list[str], list[float]]:
        return self.lines, self.scores

    def close(self) -> None:
        self.closed = True


class _FakePaddleEngine:
    def __init__(self) -> None:
        self.received_image: object | None = None

    def predict(self, input: object) -> list[dict[str, object]]:
        self.received_image = input
        return [
            {
                "res": {
                    "rec_texts": np.asarray(["Local OCR"]),
                    "rec_scores": np.asarray([0.95], dtype=np.float32),
                }
            }
        ]


class _FakeWindowProvider:
    def __init__(self, window: WindowContext | None) -> None:
        self.window = window

    def get_active_window(self) -> WindowContext | None:
        return self.window


class _FakeIdleDetector:
    def __init__(self, idle_seconds: float) -> None:
        self.value = idle_seconds

    def idle_seconds(self) -> float:
        return self.value


class _FakeCapture:
    def __init__(self, frame: CapturedFrame | None = None) -> None:
        self.frame = frame or CapturedFrame(bytes([0, 0, 0, 255] * 4), 2, 2, 0, 0)
        self.calls = 0
        self.closed = False

    def capture(
        self,
        window_bounds: tuple[int, int, int, int] | None,
    ) -> CapturedFrame | None:
        self.calls += 1
        return self.frame

    def close(self) -> None:
        self.closed = True


class _FakeChangeDetector:
    def __init__(self, changed: bool) -> None:
        self.changed = changed
        self.calls = 0

    def has_significant_change(self, frame: CapturedFrame) -> bool:
        self.calls += 1
        return self.changed

    def reset(self) -> None:
        pass


class _FakeOCRProcessor:
    def __init__(self, result: OCRResult | None = None) -> None:
        self.result = result or OCRResult("local text", 0.9)
        self.calls = 0
        self.closed = False

    def process(self, frame: CapturedFrame) -> OCRResult:
        self.calls += 1
        return self.result

    def close(self) -> None:
        self.closed = True


class _FakeMSSScreenshot:
    bgra = bytes([10, 20, 30, 255])
    width = 1
    height = 1


class _FakeMSSSession:
    monitors = [
        {"left": -100, "top": 0, "width": 300, "height": 100},
        {"left": -100, "top": 0, "width": 100, "height": 100},
        {"left": 0, "top": 0, "width": 200, "height": 100},
    ]

    def __init__(self) -> None:
        self.grabbed: dict[str, int] | None = None
        self.closed = False

    def grab(self, monitor: dict[str, int]) -> _FakeMSSScreenshot:
        self.grabbed = monitor
        return _FakeMSSScreenshot()

    def close(self) -> None:
        self.closed = True


class ScreenCaptureTests(unittest.TestCase):
    def test_captures_only_the_foreground_window_region(self) -> None:
        session = _FakeMSSSession()
        capture = MSSScreenCapture(lambda: session)

        frame = capture.capture((-50, 20, -10, 80))

        self.assertIsNotNone(frame)
        assert frame is not None
        self.assertEqual(frame.left, -50)
        self.assertEqual(frame.width, 1)
        self.assertEqual(
            session.grabbed,
            {"left": -50, "top": 20, "width": 40, "height": 60},
        )
        capture.close()
        self.assertTrue(session.closed)

    def test_does_not_capture_a_full_display_when_window_bounds_are_unavailable(self) -> None:
        session = _FakeMSSSession()
        capture = MSSScreenCapture(lambda: session)

        frame = capture.capture(None)

        self.assertIsNone(frame)
        self.assertIsNone(session.grabbed)


class ForegroundWindowTests(unittest.TestCase):
    def test_reads_foreground_metadata_without_capturing_window_contents(self) -> None:
        provider = WindowsForegroundWindowProvider()
        with (
            patch(
                "paws_ai.monitoring.capture.windows.win32gui.GetForegroundWindow",
                return_value=123,
            ),
            patch(
                "paws_ai.monitoring.capture.windows.win32gui.GetWindowText",
                return_value="Local project",
            ),
            patch(
                "paws_ai.monitoring.capture.windows.win32process.GetWindowThreadProcessId",
                return_value=(1, 456),
            ),
            patch(
                "paws_ai.monitoring.capture.windows.win32api.OpenProcess",
                return_value=object(),
            ),
            patch(
                "paws_ai.monitoring.capture.windows.win32process.GetModuleFileNameEx",
                return_value=r"C:\Apps\editor.exe",
            ),
            patch(
                "paws_ai.monitoring.capture.windows.win32gui.GetWindowRect",
                return_value=(10, 20, 410, 320),
            ),
            patch("paws_ai.monitoring.capture.windows.win32api.CloseHandle") as close_handle,
        ):
            window = provider.get_active_window()

        self.assertIsNotNone(window)
        assert window is not None
        self.assertEqual(window.application, "editor.exe")
        self.assertEqual(window.process_name, "editor.exe")
        self.assertEqual(window.window_title, "Local project")
        self.assertEqual(window.bounds, (10, 20, 410, 320))
        self.assertFalse(window.is_locked)
        close_handle.assert_called_once()

    def test_does_not_read_metadata_when_no_foreground_window_exists(self) -> None:
        provider = WindowsForegroundWindowProvider()
        with (
            patch(
                "paws_ai.monitoring.capture.windows.win32gui.GetForegroundWindow",
                return_value=0,
            ),
            patch(
                "paws_ai.monitoring.capture.windows.win32gui.GetWindowText"
            ) as get_title,
        ):
            self.assertIsNone(provider.get_active_window())

        get_title.assert_not_called()


class CaptureSchedulerTests(unittest.TestCase):
    def test_interval_increases_for_unchanged_screens_and_resets_on_change(self) -> None:
        scheduler = CaptureScheduler(5, 60, 45)

        self.assertEqual(scheduler.record_result(True, False), 5)
        self.assertEqual(scheduler.record_result(False, False), 10)
        self.assertEqual(scheduler.record_result(False, False), 20)
        self.assertEqual(scheduler.record_result(False, False), 40)
        self.assertEqual(scheduler.record_result(False, False), 60)
        self.assertEqual(scheduler.record_result(False, False), 60)
        self.assertEqual(scheduler.record_result(True, False), 5)

    def test_idle_uses_longer_interval_and_resets_unchanged_counter(self) -> None:
        scheduler = CaptureScheduler(5, 60, 45)
        scheduler.record_result(False, False)

        self.assertEqual(scheduler.record_result(False, True), 45)
        self.assertEqual(scheduler.record_result(False, False), 10)

    def test_rejects_invalid_capture_intervals(self) -> None:
        with self.assertRaises(ValueError):
            CaptureScheduler(0, 60, 60)
        with self.assertRaises(ValueError):
            CaptureScheduler(5, 4, 60)


class IdleDetectionTests(unittest.TestCase):
    def test_converts_elapsed_win32_ticks_to_seconds(self) -> None:
        detector = WindowsIdleDetector(
            last_input_provider=lambda: (100, 0),
            tick_count_provider=lambda: 5600,
        )

        self.assertAlmostEqual(detector.idle_seconds(), 5.5)

    def test_handles_32_bit_tick_count_wraparound(self) -> None:
        detector = WindowsIdleDetector(
            last_input_provider=lambda: (0xFFFFFF00, 0),
            tick_count_provider=lambda: 0x100,
        )

        self.assertAlmostEqual(detector.idle_seconds(), 0.512)

    def test_accepts_integer_last_input_value(self) -> None:
        detector = WindowsIdleDetector(
            last_input_provider=lambda: 1000,
            tick_count_provider=lambda: 3500,
        )

        self.assertAlmostEqual(detector.idle_seconds(), 2.5)

    def test_accepts_dwtime_attribute_object(self) -> None:
        class _LastInputStruct:
            dwTime = 2000

        detector = WindowsIdleDetector(
            last_input_provider=_LastInputStruct,
            tick_count_provider=lambda: 4500,
        )

        self.assertAlmostEqual(detector.idle_seconds(), 2.5)

    def test_rejects_invalid_and_boolean_last_input_values(self) -> None:
        for bad_value in (True, False, None, "1000", ()):
            detector = WindowsIdleDetector(
                last_input_provider=lambda value=bad_value: value,
                tick_count_provider=lambda: 5000,
            )
            with self.assertRaises(RuntimeError):
                detector.idle_seconds()


class ExclusionPolicyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.policy = ExclusionPolicy(
            excluded_processes=("company_vault.exe",),
            sensitive_title_terms=("medical portal",),
        )

    def test_excludes_password_managers_by_default(self) -> None:
        window = WindowContext("KeePass", "keepass.exe", "Vault")

        self.assertEqual(
            self.policy.exclusion_reason(window),
            "sensitive application",
        )

    def test_excludes_sensitive_titles_and_locked_desktops(self) -> None:
        sensitive_title = WindowContext(
            "Browser",
            "browser.exe",
            "Medical Portal - Records",
        )
        locked = WindowContext(
            "Windows",
            "lockapp.exe",
            "Lock screen",
            is_locked=True,
        )

        self.assertEqual(
            self.policy.exclusion_reason(sensitive_title),
            "sensitive window title",
        )
        self.assertEqual(
            self.policy.exclusion_reason(
                WindowContext("Unknown", "unknown.exe", "Vault")
            ),
            "sensitive window title",
        )
        self.assertEqual(self.policy.exclusion_reason(locked), "lock screen")

    def test_does_not_classify_an_application_as_distracting(self) -> None:
        window = WindowContext("Video Player", "player.exe", "Tutorial")

        self.assertIsNone(self.policy.exclusion_reason(window))


class OCRPipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.frame = CapturedFrame(bytes([0, 0, 0, 255] * 4), 2, 2, 0, 0)

    def test_extracts_local_text_and_mean_confidence(self) -> None:
        processor = OCRProcessor(
            _FakeRecognizer(["A local heading", "A paragraph"], [0.8, 1.0])
        )

        result = processor.process(self.frame)

        self.assertEqual(result.text, "A local heading\nA paragraph")
        self.assertAlmostEqual(result.confidence, 0.9)

    def test_suppresses_ocr_text_when_sensitive_fields_are_detected(self) -> None:
        processor = OCRProcessor(
            _FakeRecognizer(["Username", "Password", "sample-secret"])
        )

        result = processor.process(self.frame)

        self.assertIsNone(result.text)
        self.assertEqual(result.confidence, 0.0)
        self.assertTrue(result.suppressed_sensitive_content)

    def test_closes_the_recognizer(self) -> None:
        recognizer = _FakeRecognizer([])
        OCRProcessor(recognizer).close()

        self.assertTrue(recognizer.closed)

    def test_paddle_v3_result_shape_is_adapted_without_writing_images(self) -> None:
        recognizer = PaddleOCRRecognizer()
        engine = _FakePaddleEngine()
        recognizer._engine = engine

        lines, scores = recognizer.recognize(self.frame)

        self.assertEqual(lines, ["Local OCR"])
        self.assertEqual(len(scores), 1)
        self.assertAlmostEqual(scores[0], 0.95, delta=1e-7)
        self.assertEqual(
            getattr(engine.received_image, "shape", None),
            (2, 2, 3),
        )

    def test_paddle_engine_disables_mkldnn_to_avoid_pir_not_implemented_error(self) -> None:
        captured_kwargs: dict[str, object] = {}

        class _FakePaddleOCR:
            def __init__(self, **kwargs: object) -> None:
                if kwargs.get("enable_mkldnn", True):
                    raise NotImplementedError("ConvertPirAttribute2RuntimeAttribute")
                captured_kwargs.update(kwargs)

            def predict(self, input: object) -> list[object]:
                return [{"res": {"rec_texts": ["Safe text"], "rec_scores": [0.99]}}]

        fake_module = types.ModuleType("paddleocr")
        fake_module.PaddleOCR = _FakePaddleOCR
        recognizer = PaddleOCRRecognizer()
        with patch.dict(sys.modules, {"paddleocr": fake_module}):
            lines, scores = recognizer.recognize(self.frame)

        self.assertEqual(captured_kwargs.get("enable_mkldnn"), False)
        self.assertEqual(lines, ["Safe text"])
        self.assertEqual(scores, [0.99])


class ScreenChangeTests(unittest.TestCase):
    def test_skips_identical_frames_and_detects_large_changes(self) -> None:
        detector = OpenCVScreenChangeDetector(
            change_ratio_threshold=0.1,
            scale=1.0,
        )
        black = CapturedFrame(bytes([0, 0, 0, 255] * 16), 4, 4, 0, 0)
        white = CapturedFrame(bytes([255, 255, 255, 255] * 16), 4, 4, 0, 0)

        self.assertTrue(detector.has_significant_change(black))
        self.assertFalse(detector.has_significant_change(black))
        self.assertTrue(detector.has_significant_change(white))

    def test_ignores_small_pixel_changes_below_ratio_threshold(self) -> None:
        detector = OpenCVScreenChangeDetector(
            change_ratio_threshold=0.2,
            pixel_difference_threshold=10,
            scale=1.0,
        )
        black = CapturedFrame(bytes([0, 0, 0, 255] * 16), 4, 4, 0, 0)
        almost_black = bytearray(black.bgra)
        almost_black[0:4] = bytes([255, 255, 255, 255])
        small_change = CapturedFrame(bytes(almost_black), 4, 4, 0, 0)

        detector.has_significant_change(black)
        self.assertFalse(detector.has_significant_change(small_change))

    def test_treats_window_size_changes_as_new_frames(self) -> None:
        detector = OpenCVScreenChangeDetector(scale=1.0)
        small_frame = CapturedFrame(bytes([0, 0, 0, 255] * 4), 2, 2, 0, 0)
        large_frame = CapturedFrame(bytes([255, 255, 255, 255] * 16), 4, 4, 0, 0)

        self.assertTrue(detector.has_significant_change(small_frame))
        self.assertTrue(detector.has_significant_change(large_frame))


class ActivityPipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.window = WindowContext(
            application="Editor",
            process_name="editor.exe",
            window_title="Project",
            bounds=(0, 0, 200, 200),
        )
        self.capture = _FakeCapture()
        self.change_detector = _FakeChangeDetector(True)
        self.ocr = _FakeOCRProcessor()
        self.monotonic_value = 10.0
        self.pipeline = ActivityPipeline(
            window_provider=_FakeWindowProvider(self.window),
            idle_detector=_FakeIdleDetector(0),
            capture=self.capture,
            change_detector=self.change_detector,
            ocr=self.ocr,
            exclusion_policy=ExclusionPolicy(),
            scheduler=CaptureScheduler(5, 60, 60),
            idle_threshold_seconds=120,
            now=lambda: datetime(2026, 12, 9, 12, tzinfo=UTC),
            monotonic=lambda: self.monotonic_value,
        )

    def test_changed_screen_runs_ocr_and_emits_an_observation(self) -> None:
        result = self.pipeline.poll()

        self.assertIsNotNone(result.observation)
        assert result.observation is not None
        self.assertEqual(result.observation.ocr_text, "local text")
        self.assertTrue(result.observation.screen_changed)
        self.assertEqual(self.ocr.calls, 1)
        self.assertEqual(result.next_interval_seconds, 5)

    def test_missing_foreground_window_is_reported_as_the_stop_stage(self) -> None:
        self.pipeline._window_provider = _FakeWindowProvider(None)

        with self.assertLogs("paws_ai.monitoring", level="INFO") as captured:
            result = self.pipeline.poll()

        self.assertIsNone(result.observation)
        self.assertEqual(self.capture.calls, 0)
        log_output = "\n".join(captured.output)
        self.assertIn("stage=foreground_detection", log_output)
        self.assertIn("success=false", log_output)
        self.assertIn("error_category=foreground_unavailable", log_output)
        self.assertIn("stage=observation_generation", log_output)

    def test_excluded_window_is_reported_without_logging_its_title(self) -> None:
        self.pipeline._window_provider = _FakeWindowProvider(
            WindowContext(
                "Password Vault",
                "keepass.exe",
                "PRIVATE_WINDOW_SENTINEL",
            )
        )

        with self.assertLogs("paws_ai.monitoring", level="INFO") as captured:
            result = self.pipeline.poll()

        self.assertIsNone(result.observation)
        self.assertEqual(self.capture.calls, 0)
        log_output = "\n".join(captured.output)
        self.assertIn("stage=privacy_exclusion", log_output)
        self.assertIn("error_category=excluded_window", log_output)
        self.assertIn("stage=observation_generation", log_output)
        self.assertNotIn("PRIVATE_WINDOW_SENTINEL", log_output)

    def test_stage_diagnostics_exclude_window_titles_and_ocr_text(self) -> None:
        self.pipeline._window_provider = _FakeWindowProvider(
            WindowContext(
                application="editor.exe",
                process_name="editor.exe",
                window_title="PRIVATE_WINDOW_SENTINEL",
                bounds=(0, 0, 200, 200),
            )
        )
        self.ocr.result = OCRResult("PRIVATE_OCR_SENTINEL", 0.9)

        with self.assertLogs("paws_ai.monitoring", level="INFO") as captured:
            result = self.pipeline.poll()

        self.assertIsNotNone(result.observation)
        log_output = "\n".join(captured.output)
        self.assertIn("stage=foreground_detection", log_output)
        self.assertIn("stage=capture", log_output)
        self.assertIn("stage=screen_change_detection", log_output)
        self.assertIn("stage=ocr", log_output)
        self.assertIn("stage=observation_generation", log_output)
        self.assertIn("timestamp=", log_output)
        self.assertIn("observation_count=1", log_output)
        self.assertIn("processing_duration_ms=", log_output)
        self.assertNotIn("PRIVATE_WINDOW_SENTINEL", log_output)
        self.assertNotIn("PRIVATE_OCR_SENTINEL", log_output)

    def test_missing_frame_is_reported_as_the_observation_stop_stage(self) -> None:
        self.capture.frame = None

        with self.assertLogs("paws_ai.monitoring", level="INFO") as captured:
            result = self.pipeline.poll()

        self.assertIsNone(result.observation)
        log_output = "\n".join(captured.output)
        self.assertIn(
            "stage=capture",
            log_output,
        )
        self.assertIn("success=false", log_output)
        self.assertIn("error_category=frame_unavailable", log_output)
        self.assertIn("stage=observation_generation", log_output)

    def test_unchanged_screen_records_activity_without_repeating_ocr(self) -> None:
        self.change_detector.changed = False
        with self.assertLogs("paws_ai.monitoring", level="INFO") as captured:
            first_result = self.pipeline.poll()
        self.assertEqual(first_result.next_interval_seconds, 10)
        self.monotonic_value = 15.0

        result = self.pipeline.poll()

        self.assertIsNotNone(result.observation)
        assert result.observation is not None
        self.assertIsNone(result.observation.ocr_text)
        self.assertEqual(result.observation.duration_seconds, 5)
        self.assertFalse(result.observation.screen_changed)
        self.assertEqual(self.ocr.calls, 0)
        self.assertEqual(result.next_interval_seconds, 20)
        log_output = "\n".join(captured.output)
        self.assertIn("stage=screen_change_detection", log_output)
        self.assertIn("stage=ocr", log_output)
        self.assertIn("error_category=screen_unchanged", log_output)
        self.assertIn("stage=observation_generation", log_output)

    def test_idle_user_is_recorded_without_screen_capture(self) -> None:
        self.pipeline._idle_detector = _FakeIdleDetector(300)

        result = self.pipeline.poll()

        self.assertIsNotNone(result.observation)
        assert result.observation is not None
        self.assertTrue(result.observation.is_idle)
        self.assertEqual(self.capture.calls, 0)
        self.assertEqual(self.ocr.calls, 0)
        self.assertEqual(result.next_interval_seconds, 60)

    def test_sensitive_window_is_never_captured(self) -> None:
        self.pipeline._window_provider = _FakeWindowProvider(
            WindowContext("Password Vault", "keepass.exe", "Vault")
        )

        result = self.pipeline.poll()

        self.assertIsNone(result.observation)
        self.assertEqual(self.capture.calls, 0)
        self.assertEqual(self.ocr.calls, 0)

    def test_idle_sensitive_window_uses_idle_interval_without_capture(self) -> None:
        self.pipeline._window_provider = _FakeWindowProvider(
            WindowContext("Password Vault", "keepass.exe", "Vault")
        )
        self.pipeline._idle_detector = _FakeIdleDetector(300)

        result = self.pipeline.poll()

        self.assertIsNone(result.observation)
        self.assertEqual(self.capture.calls, 0)
        self.assertEqual(result.next_interval_seconds, 60)

    def test_pause_cancellation_discards_capture_before_ocr(self) -> None:
        result = self.pipeline.poll(cancelled=lambda: True)

        self.assertIsNone(result.observation)
        self.assertEqual(self.capture.calls, 0)
        self.assertEqual(self.ocr.calls, 0)

    def test_close_releases_capture_and_ocr_components(self) -> None:
        self.pipeline.close()

        self.assertTrue(self.capture.closed)
        self.assertTrue(self.ocr.closed)


if __name__ == "__main__":
    unittest.main()
