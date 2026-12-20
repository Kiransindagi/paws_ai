import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path

from PySide6.QtWidgets import QApplication

from paws_ai.app.tray import PetTray
from paws_ai.core.config import Settings
from paws_ai.monitoring.models import ActivityObservation
from paws_ai.monitoring.pipeline import PollResult
from paws_ai.monitoring.service import ActivityMonitoringController
from paws_ai.storage.database import ActivityStore


class _FakePipeline:
    def __init__(self) -> None:
        self.polled = threading.Event()
        self.closed = threading.Event()

    def poll(self, cancelled=None) -> PollResult:
        if cancelled is not None and cancelled():
            return PollResult(None, 0.05)
        self.polled.set()
        observation = ActivityObservation(
            observed_at=datetime.now().astimezone(),
            application="editor.exe",
            process_name="editor.exe",
            window_title="Local project",
            ocr_text=None,
        )
        return PollResult(observation, 0.05)

    def close(self) -> None:
        self.closed.set()


class MonitoringTrayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.application = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.monitoring_calls: list[bool] = []
        self.tray = PetTray(
            toggle_callback=lambda: None,
            movement_callback=lambda: None,
            quit_callback=lambda: None,
            monitoring_callback=self.monitoring_calls.append,
        )

    def tearDown(self) -> None:
        self.tray.icon.hide()
        self.tray.menu.deleteLater()
        self.application.processEvents()

    def test_monitoring_is_visible_and_off_until_the_user_enables_it(self) -> None:
        action = self.tray.monitoring_action

        self.assertTrue(action.isCheckable())
        self.assertFalse(action.isChecked())
        self.assertEqual(action.text(), "Enable local monitoring")
        self.assertIn("monitoring off", self.tray.icon.toolTip())

        action.trigger()

        self.assertEqual(self.monitoring_calls, [True])

    def test_monitoring_state_updates_menu_label_and_tray_indicator(self) -> None:
        self.tray.set_monitoring_enabled(True)

        self.assertTrue(self.tray.monitoring_action.isChecked())
        self.assertEqual(
            self.tray.monitoring_action.text(),
            "Pause local monitoring",
        )
        self.assertIn("monitoring active", self.tray.icon.toolTip())

        self.tray.set_monitoring_enabled(False)
        self.assertFalse(self.tray.monitoring_action.isChecked())

    def test_monitoring_action_can_be_disabled_without_a_tray(self) -> None:
        self.tray.set_monitoring_available(False)

        self.assertFalse(self.tray.monitoring_action.isEnabled())

    def test_settings_action_is_only_enabled_when_a_callback_is_available(self) -> None:
        self.assertFalse(self.tray.settings_action.isEnabled())

        tray_with_settings = PetTray(
            toggle_callback=lambda: None,
            movement_callback=lambda: None,
            quit_callback=lambda: None,
            settings_callback=lambda: None,
        )
        try:
            self.assertTrue(tray_with_settings.settings_action.isEnabled())
            self.assertEqual(tray_with_settings.settings_action.text(), "Pet settings...")
        finally:
            tray_with_settings.icon.hide()
            tray_with_settings.menu.deleteLater()


class MonitoringControllerTests(unittest.TestCase):
    def test_controller_does_not_create_capture_pipeline_until_opted_in(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            pipeline_calls: list[bool] = []

            def create_pipeline(_settings: Settings):
                pipeline_calls.append(True)
                raise AssertionError("Monitoring must remain off by default.")

            controller = ActivityMonitoringController(
                Settings(
                    activity_database_path=Path(directory) / "activity.sqlite3"
                ),
                pipeline_factory=create_pipeline,
            )
            controller.start_background()
            time.sleep(0.1)
            controller.shutdown()

            self.assertFalse(controller.is_enabled)
            self.assertEqual(pipeline_calls, [])

    def test_monitoring_can_pause_resume_and_persist_mocked_observations(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            pipelines: list[_FakePipeline] = []
            pipeline_created = threading.Event()

            def create_pipeline(_settings: Settings) -> _FakePipeline:
                pipeline = _FakePipeline()
                pipelines.append(pipeline)
                pipeline_created.set()
                return pipeline

            database_path = Path(directory) / "activity.sqlite3"
            controller = ActivityMonitoringController(
                Settings(activity_database_path=database_path),
                pipeline_factory=create_pipeline,
            )
            store = ActivityStore(database_path)
            try:
                controller.set_enabled(True)
                self.assertTrue(pipeline_created.wait(timeout=3))
                self.assertTrue(pipelines[0].polled.wait(timeout=3))

                deadline = time.monotonic() + 3
                while store.observation_count() == 0 and time.monotonic() < deadline:
                    time.sleep(0.01)
                self.assertGreater(store.observation_count(), 0)

                controller.set_enabled(False)
                self.assertTrue(pipelines[0].closed.wait(timeout=3))
                paused_count = store.observation_count()
                time.sleep(0.1)
                self.assertEqual(store.observation_count(), paused_count)

                controller.set_enabled(True)
                deadline = time.monotonic() + 3
                while len(pipelines) < 2 and time.monotonic() < deadline:
                    time.sleep(0.01)
                self.assertEqual(len(pipelines), 2)
                self.assertTrue(pipelines[1].polled.wait(timeout=3))
            finally:
                controller.shutdown()

            self.assertFalse(controller.is_enabled)
            self.assertTrue(pipelines[-1].closed.is_set())

    def test_persistence_diagnostics_report_count_without_observation_content(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "activity.sqlite3"
            controller = ActivityMonitoringController(
                Settings(activity_database_path=database_path),
                pipeline_factory=lambda _settings: _FakePipeline(),
            )
            store = ActivityStore(database_path)
            store.initialize()
            try:
                with self.assertLogs(
                    "paws_ai.monitoring.service",
                    level="INFO",
                ) as captured:
                    controller.set_enabled(True)
                    deadline = time.monotonic() + 3
                    while store.observation_count() == 0 and time.monotonic() < deadline:
                        time.sleep(0.01)
                    controller.set_enabled(False)
            finally:
                controller.shutdown()

            self.assertGreater(store.observation_count(), 0)
            log_output = "\n".join(captured.output)
            self.assertIn("stage=worker_start", log_output)
            self.assertIn("stage=sqlite_initialize", log_output)
            self.assertIn("stage=sqlite_persistence", log_output)
            self.assertIn("success=true", log_output)
            self.assertIn("observation_count=1", log_output)
            self.assertNotIn("Local project", log_output)

    def test_shutdown_is_idempotent_and_rejects_new_monitoring_work(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "activity.sqlite3"
            controller = ActivityMonitoringController(
                Settings(activity_database_path=database_path),
                pipeline_factory=lambda _settings: _FakePipeline(),
            )
            with self.assertLogs("paws_ai.monitoring.service", level="INFO") as captured:
                controller.start_background()
                controller.shutdown()
                controller.shutdown()
                controller.set_enabled(True)

            self.assertFalse(controller.is_enabled)
            self.assertFalse(controller._thread.is_alive())
            log_output = "\n".join(captured.output)
            self.assertIn("stage=worker_shutdown", log_output)
            self.assertIn("success=true", log_output)
            self.assertNotIn("worker_still_running", log_output)

    def test_shutdown_during_active_poll_cancels_work_and_closes_pipeline(self) -> None:
        class _BlockingPipeline:
            def __init__(self) -> None:
                self.poll_entered = threading.Event()
                self.closed = threading.Event()

            def poll(self, cancelled=None):
                self.poll_entered.set()
                deadline = time.monotonic() + 2.0
                while time.monotonic() < deadline:
                    if cancelled is not None and cancelled():
                        return type(
                            "_Res",
                            (),
                            {"observation": None, "next_interval_seconds": 5.0},
                        )()
                    time.sleep(0.01)
                return type("_Res", (), {"observation": None, "next_interval_seconds": 5.0})()

            def close(self) -> None:
                self.closed.set()

        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "activity.sqlite3"
            pipeline = _BlockingPipeline()
            controller = ActivityMonitoringController(
                Settings(activity_database_path=database_path),
                pipeline_factory=lambda _settings: pipeline,
            )
            store = ActivityStore(database_path)
            with self.assertLogs("paws_ai.monitoring.service", level="INFO") as captured:
                controller.set_enabled(True)
                self.assertTrue(pipeline.poll_entered.wait(timeout=3.0))
                controller.shutdown(timeout_seconds=2.0)

            self.assertFalse(controller.is_enabled)
            self.assertFalse(controller._thread.is_alive())
            self.assertTrue(pipeline.closed.is_set())
            self.assertEqual(store.observation_count(), 0)
            log_output = "\n".join(captured.output)
            self.assertNotIn("worker_still_running", log_output)


if __name__ == "__main__":
    unittest.main()
