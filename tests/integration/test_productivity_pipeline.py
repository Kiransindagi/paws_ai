"""Integration tests for Part 3: productivity intelligence, taxonomy, summaries,
configuration resolution, inference diagnostics, and live dashboard refresh.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from paws_ai.core.config import Settings
from paws_ai.core.taxonomy import (
    ActivityCategory,
    category_label,
    classify_productivity,
    normalize_stored_category,
    parse_model_category,
)
from paws_ai.dashboard.data import DashboardData
from paws_ai.dashboard.window import DashboardWindow
from paws_ai.intelligence.analytics.engine import (
    AnalyticsEngine,
    analytics_from_summary_payload,
    compute_rolling_history,
)
from paws_ai.intelligence.classification.classifier import ActivityClassifier, InvalidClassification
from paws_ai.intelligence.models import InferenceStatus
from paws_ai.intelligence.providers.ollama import (
    InferenceResponse,
    LocalAIError,
    LocalModel,
    RuntimeStatus,
)
from paws_ai.intelligence.service import ActivityIntelligenceController
from paws_ai.intelligence.settings import LocalAISettings, resolve_local_ai_settings
from paws_ai.intelligence.summaries.builder import (
    RECOMMENDATION_KEYS,
    SummaryPrompt,
    build_daily_summary,
    build_local_summary,
    build_summary_with_optional_ai,
)
from paws_ai.monitoring.models import ActivityObservation, MonitoringHealth
from paws_ai.storage.database import ActivityStore
from paws_ai.storage.retention import RetentionManager


def _obs(
    dt: datetime,
    *,
    app: str = "Code.exe",
    title: str = "main.py - VS Code",
    category: str = "coding",
    duration: float = 300.0,
    is_idle: bool = False,
    ocr_text: str | None = "def main(): pass",
    ocr_suppressed: bool = False,
) -> ActivityObservation:
    return ActivityObservation(
        observed_at=dt,
        application=app,
        process_name=app,
        window_title=title,
        ocr_text=ocr_text,
        activity_category=category,
        confidence=0.85,
        duration_seconds=duration,
        is_idle=is_idle,
        screen_changed=True,
        ocr_suppressed_sensitive=ocr_suppressed,
    )


class _Signal:
    def __init__(self) -> None:
        self._slots: list = []

    def connect(self, slot) -> None:
        self._slots.append(slot)

    def emit(self, *args) -> None:
        for slot in list(self._slots):
            slot(*args)


class _FakeMonitoring:
    def __init__(self) -> None:
        self.monitoring_changed = _Signal()
        self.status_changed = _Signal()
        self.observation_saved = _Signal()
        self.is_enabled = False

    def health_snapshot(self) -> MonitoringHealth:
        return MonitoringHealth(
            state="running" if self.is_enabled else "disabled",
            enabled=self.is_enabled,
            observation_count=4,
            ocr_worker_state="ready" if self.is_enabled else "stopped",
            ocr_worker_pid=4242 if self.is_enabled else None,
            ocr_queue_depth=1,
            ocr_dropped_frames=2,
            ocr_timeout_count=0,
            ocr_crash_count=1,
            ocr_restart_count=1,
            last_capture_ms=12.5,
            last_ocr_ms=420.0,
            last_db_write_ms=3.2,
        )

    def set_enabled(self, enabled: bool) -> None:
        self.is_enabled = enabled
        self.monitoring_changed.emit(enabled)


class _FakeIntelligence:
    def __init__(self) -> None:
        self.runtime_status_changed = _Signal()
        self.inference_status_changed = _Signal()
        self.classification_completed = _Signal()
        self.runtime_status = RuntimeStatus(
            available=False,
            error="Connection refused",
        )
        self.inference_status = InferenceStatus(
            state="insufficient_memory",
            reason="Skipped: 'qwen3:8b' requires 6.2 GiB free RAM; 0.8 GiB available.",
            model_name="qwen3:8b",
            provider_available=True,
            last_skip_reason="insufficient_memory",
            skipped_count=3,
        )


class ProductivityPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def _pump_until(self, predicate, timeout: float = 5.0) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.app.processEvents()
            if predicate():
                return True
            time.sleep(0.01)
        return predicate()

    # 1. Today's analytics without a summary row
    def test_today_analytics_work_without_daily_summary(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = ActivityStore(Path(directory) / "activity.sqlite3")
            store.initialize()
            today = datetime.now().astimezone().date()
            tz = datetime.now().astimezone().tzinfo
            base = datetime(today.year, today.month, today.day, 9, 0, tzinfo=tz)
            for i in range(4):
                store.add_observation(
                    _obs(base + timedelta(minutes=i * 5), category="coding", duration=300.0)
                )
            store.add_observation(
                _obs(
                    base + timedelta(minutes=25),
                    app="Browser",
                    category="entertainment",
                    duration=180.0,
                )
            )

            engine = AnalyticsEngine(store)
            today_analytics = engine.get_today_analytics(today)
            self.assertIsNotNone(today_analytics)
            assert today_analytics is not None
            self.assertEqual(today_analytics.productive_seconds, 1200.0)
            self.assertEqual(today_analytics.unproductive_seconds, 180.0)
            self.assertEqual(len(today_analytics.work_sessions), 1)
            self.assertEqual(today_analytics.total_context_switches, 1)
            self.assertEqual(today_analytics.most_productive_category, "coding")
            self.assertEqual(today_analytics.peak_productive_hour, 9)

            snapshot = DashboardData(store).snapshot(today)
            self.assertIsNotNone(snapshot.today)
            assert snapshot.today is not None
            self.assertEqual(snapshot.today.source, "live")
            self.assertEqual(snapshot.today.productive_seconds, 1200.0)
            self.assertEqual(snapshot.today.unproductive_seconds, 180.0)
            self.assertEqual(len(snapshot.today.work_sessions), 1)

    # 2. Historical analytics persistence surviving 24h observation retention
    def test_historical_analytics_survive_observation_deletion(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = ActivityStore(Path(directory) / "activity.sqlite3")
            store.initialize()
            tz = datetime.now().astimezone().tzinfo
            past_day = date(2026, 12, 10)
            base = datetime(past_day.year, past_day.month, past_day.day, 10, 0, tzinfo=tz)
            for i in range(3):
                store.add_observation(
                    _obs(base + timedelta(minutes=i * 5), category="coding", duration=600.0)
                )
            store.add_observation(
                _obs(
                    base + timedelta(minutes=20),
                    app="Slack.exe",
                    category="communication",
                    duration=300.0,
                )
            )
            store.add_observation(
                _obs(
                    base + timedelta(minutes=25),
                    app="Video.exe",
                    category="entertainment",
                    duration=300.0,
                )
            )

            manager = RetentionManager(store, summary_generator=build_daily_summary)
            now = datetime(2026, 12, 13, 12, 0, tzinfo=tz)
            report = manager.run(now)
            self.assertEqual(report.summaries_created, 1)
            self.assertEqual(report.observations_deleted, 5)
            self.assertEqual(store.observations_for_date(past_day), [])

            engine = AnalyticsEngine(store)
            restored = engine.get_analytics_for_date(past_day)
            self.assertIsNotNone(restored)
            assert restored is not None
            self.assertEqual(restored.productive_seconds, 1800.0)
            self.assertEqual(restored.neutral_seconds, 300.0)
            self.assertEqual(restored.unproductive_seconds, 300.0)
            self.assertEqual(len(restored.work_sessions), 1)
            self.assertEqual(restored.total_context_switches, 2)
            self.assertGreater(restored.distraction_score, 0.0)
            self.assertEqual(restored.most_productive_category, "coding")
            self.assertEqual(restored.peak_productive_hour, 10)

            rolling = compute_rolling_history(store, past_day, days_back=7)
            self.assertEqual(len(rolling.days), 1)
            self.assertEqual(rolling.days[0].productive_seconds, 1800.0)

            snap = DashboardData(store).snapshot(past_day)
            assert snap.today is not None
            self.assertEqual(snap.today.productive_seconds, 1800.0)
            self.assertEqual(snap.today.neutral_seconds, 300.0)
            self.assertEqual(snap.today.unproductive_seconds, 300.0)
            self.assertEqual(snap.today.source, "summary")

    # 3. Daily summary generation + local deterministic fallback
    def test_build_daily_summary_and_local_summary_persist_analytics(self) -> None:
        day = date(2026, 12, 15)
        base = datetime(2026, 12, 15, 14, 0, tzinfo=UTC)
        observations = [
            _obs(base + timedelta(minutes=i * 5), category="coding", duration=600.0)
            for i in range(4)
        ]
        summary = build_daily_summary(day, observations, base + timedelta(hours=4))
        self.assertEqual(summary.payload["summary_method"], "local_aggregate_v1")
        self.assertEqual(summary.payload["productive_seconds"], 2400.0)
        self.assertEqual(len(summary.payload["work_sessions"]), 1)

        local = build_local_summary(day, observations, base + timedelta(hours=4))
        self.assertEqual(local.payload["ai_summary_status"], "local")
        self.assertEqual(local.payload["productive_seconds"], 2400.0)
        self.assertTrue(local.payload["achievements"])
        self.assertTrue(local.payload["priorities_for_tomorrow"])

    # 4. Analytics context passed into AI summaries before commit
    def test_summary_prompt_receives_analytics_context_before_commit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = ActivityStore(Path(directory) / "activity.sqlite3")
            store.initialize()
            day = date(2026, 12, 14)
            base = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)
            observations = [
                _obs(base + timedelta(minutes=i * 5), category="coding", duration=600.0)
                for i in range(3)
            ]
            for obs in observations:
                store.add_observation(obs)

            captured_prompt: dict[str, str] = {}
            provider = MagicMock()

            def fake_chat(_model, _sys, user):
                captured_prompt["user"] = user
                return InferenceResponse({key: ["ok"] for key in RECOMMENDATION_KEYS}, 0.1)

            provider.chat_json.side_effect = fake_chat
            engine = AnalyticsEngine(store)
            generator = build_summary_with_optional_ai(
                provider,
                lambda: LocalAISettings(local_ai_enabled=True, activity_insights_enabled=True),
                analytics_engine=engine,
            )
            summary = generator(day, observations, base + timedelta(hours=3))
            payload = json.loads(captured_prompt["user"].split("\n", 1)[1])
            self.assertIn("analytics", payload)
            self.assertEqual(payload["analytics"]["productive_seconds"], 1800.0)
            self.assertEqual(len(payload["analytics"]["work_sessions"]), 1)
            self.assertEqual(summary.payload["productive_seconds"], 1800.0)

            # Explicit fallback_to_local preserves valid analytics on Ollama error.
            provider.chat_json.side_effect = LocalAIError("offline")
            fallback_gen = build_summary_with_optional_ai(
                provider,
                lambda: LocalAISettings(local_ai_enabled=True, activity_insights_enabled=True),
                analytics_engine=engine,
                fallback_to_local=True,
            )
            fallback_summary = fallback_gen(day, observations, base + timedelta(hours=3))
            self.assertEqual(fallback_summary.payload["ai_summary_status"], "fallback_local")
            self.assertEqual(fallback_summary.payload["ai_summary_error"], "LocalAIError")
            self.assertEqual(fallback_summary.payload["productive_seconds"], 1800.0)

            # Direct SummaryPrompt.build with explicit analytics works cleanly.
            _sys, user_prompt = SummaryPrompt.build(
                day, 1800.0, 0.0, {"coding": 1800.0}, analytics=engine.get_analytics_for_date(day)
            )
            parsed = json.loads(user_prompt.split("\n", 1)[1])
            self.assertEqual(parsed["analytics"]["productive_seconds"], 1800.0)

    # 5. Category normalization
    def test_category_normalization_and_validation(self) -> None:
        self.assertIs(parse_model_category("code_editor"), ActivityCategory.CODING)
        self.assertIs(parse_model_category("Programming"), ActivityCategory.CODING)
        self.assertIs(parse_model_category("administrative"), ActivityCategory.ADMINISTRATION)
        self.assertIs(parse_model_category("web-browsing"), ActivityCategory.BROWSING)
        self.assertIs(parse_model_category("analysis"), ActivityCategory.DATA_ANALYSIS)
        self.assertIs(parse_model_category("writing"), ActivityCategory.WRITING)
        self.assertIs(parse_model_category("reading"), ActivityCategory.READING)
        self.assertIs(parse_model_category("debugging"), ActivityCategory.DEBUGGING)
        self.assertIs(parse_model_category("idle"), ActivityCategory.IDLE)
        self.assertEqual(category_label("data_science"), "Data Science")
        self.assertEqual(category_label("administrative"), "Administration")

        classifier = ActivityClassifier()
        obs = _obs(datetime(2026, 12, 20, 10, 0, tzinfo=UTC), title="app.py")
        result = classifier.from_model_response(
            {"activity": "code_editor", "confidence": 0.9, "evidence_fields": ["window_title"]},
            obs,
            confidence_threshold=0.7,
        )
        self.assertIs(result.category, ActivityCategory.CODING)

        with self.assertRaisesRegex(InvalidClassification, "unsupported activity"):
            classifier.from_model_response(
                {
                    "activity": "command_execution",
                    "confidence": 0.9,
                    "evidence_fields": ["window_title"],
                },
                obs,
                confidence_threshold=0.7,
            )

    # 6. Legacy category compatibility
    def test_legacy_summary_payload_and_custom_categories_preserved(self) -> None:
        legacy_payload = {
            "summary_date": "2026-12-01",
            "total_active_computer_usage_seconds": 2100.0,
            "total_idle_seconds": 300.0,
            "category_durations_seconds": {
                "administrative": 300.0,
                "writing": 600.0,
                "browsing": 600.0,
                "reading": 300.0,
                "custom_workflow": 300.0,
            },
        }
        analytics = analytics_from_summary_payload(date(2026, 12, 1), legacy_payload)
        self.assertEqual(analytics.category_durations["administration"], 300.0)
        self.assertEqual(analytics.category_durations["writing"], 600.0)
        self.assertEqual(analytics.category_durations["browsing"], 600.0)
        self.assertEqual(analytics.category_durations["reading"], 300.0)
        self.assertEqual(analytics.category_durations["custom_workflow"], 300.0)
        self.assertEqual(analytics.productive_seconds, 900.0)
        self.assertEqual(analytics.unproductive_seconds, 0.0)
        self.assertEqual(analytics.neutral_seconds, 1200.0)
        self.assertEqual(normalize_stored_category("custom_workflow"), "custom_workflow")
        self.assertEqual(classify_productivity("administration"), "neutral")
        self.assertEqual(classify_productivity("administrative"), "neutral")

    # 7. Environment configuration precedence
    def test_env_config_overrides_saved_local_ai_settings(self) -> None:
        saved = LocalAISettings(
            local_ai_enabled=False,
            activity_insights_enabled=False,
            model_name="qwen3:8b",
        )
        with patch.dict(
            os.environ,
            {
                "PAWS_LOCAL_AI_ENABLED": "1",
                "PAWS_ACTIVITY_INSIGHTS_ENABLED": "1",
                "PAWS_LOCAL_AI_MODEL": "qwen3:0.6b",
            },
            clear=False,
        ):
            cfg = Settings.from_environment()
        resolved = resolve_local_ai_settings(cfg, saved)
        self.assertTrue(resolved.local_ai_enabled)
        self.assertTrue(resolved.activity_insights_enabled)
        self.assertEqual(resolved.model_name, "qwen3:0.6b")

        # Without explicit env vars, saved QSettings values win.
        cfg_default = Settings()
        self.assertEqual(resolve_local_ai_settings(cfg_default, saved), saved)

    # 8. AI inference skipped due to insufficient memory
    def test_inference_skipped_insufficient_memory_reports_clear_status(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            provider = MagicMock()
            status_updates: list[InferenceStatus] = []
            controller = ActivityIntelligenceController(
                Path(directory) / "activity.sqlite3",
                LocalAISettings(local_ai_enabled=True, model_name="qwen3:8b"),
                provider=provider,
                memory_probe=lambda: int(0.8 * 1024**3),
            )
            controller.inference_status_changed.connect(status_updates.append)
            controller._runtime_status = RuntimeStatus(
                available=True,
                version="0.33.3",
                models=(LocalModel("qwen3:8b", int(5.2 * 1024**3)),),
            )
            obs = _obs(
                datetime(2026, 12, 20, 10, 0, tzinfo=UTC),
                app="UnknownApp",
                title="misc",
                ocr_text="hello",
            )
            fallback = controller._classifier.classify_rules(obs, None)
            result = controller._try_local_model(obs, fallback, controller._preferences, 0)
            self.assertEqual(result.category, fallback.category)
            provider.chat_json.assert_not_called()
            inf = controller.inference_status
            self.assertEqual(inf.state, "insufficient_memory")
            self.assertEqual(inf.last_skip_reason, "insufficient_memory")
            self.assertEqual(inf.skipped_count, 1)
            self.assertIn("0.8 GiB", inf.reason)
            self.assertTrue(any(s.state == "insufficient_memory" for s in status_updates))

    # 9. Rule-based fallback on failure + suppressed OCR never sent
    def test_rule_fallback_on_provider_error_and_suppressed_ocr(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            provider = MagicMock()
            provider.chat_json.side_effect = LocalAIError("timeout")
            controller = ActivityIntelligenceController(
                Path(directory) / "activity.sqlite3",
                LocalAISettings(local_ai_enabled=True, model_name="qwen3:0.6b"),
                provider=provider,
                memory_probe=lambda: int(8 * 1024**3),
            )
            controller._runtime_status = RuntimeStatus(
                available=True,
                version="0.33.3",
                models=(LocalModel("qwen3:0.6b", int(0.5 * 1024**3)),),
            )

            # Suppressed OCR must skip model call completely.
            suppressed = _obs(
                datetime(2026, 12, 20, 10, 0, tzinfo=UTC),
                app="App",
                title="Misc",
                ocr_text=None,
                ocr_suppressed=True,
            )
            fallback = controller._classifier.classify_rules(suppressed, None)
            controller._try_local_model(suppressed, fallback, controller._preferences, 0)
            provider.chat_json.assert_not_called()
            self.assertEqual(
                controller.inference_status.last_skip_reason,
                "ocr_suppressed_sensitive",
            )

            # Provider failure retains rule result and records diagnostic state.
            normal = _obs(
                datetime(2026, 12, 20, 10, 1, tzinfo=UTC),
                app="App",
                title="Misc",
                ocr_text="notes",
            )
            out = controller._try_local_model(normal, fallback, controller._preferences, 0)
            self.assertEqual(out.category, fallback.category)
            self.assertEqual(controller.inference_status.state, "failed")
            self.assertEqual(controller.inference_status.failure_count, 1)
            self.assertIn("LocalAIError", controller.inference_status.last_error)

    # 10 & 11. Dashboard live refresh + monitoring health diagnostics accordion
    def test_dashboard_live_refresh_and_health_diagnostics(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = ActivityStore(Path(directory) / "activity.sqlite3")
            store.initialize()
            today = date(2026, 12, 20)
            tz = datetime.now().astimezone().tzinfo
            monitoring = _FakeMonitoring()
            intelligence = _FakeIntelligence()
            window = DashboardWindow(
                DashboardData(store),
                today_provider=lambda: today,
                monitoring=monitoring,
                intelligence=intelligence,
                confirm=lambda _t, _m: True,
            )
            try:
                # Diagnostics accordion is present on Privacy page and collapsed by default.
                self.assertFalse(window._diag_accordion._expanded)
                self.assertIn("insufficient_memory", window._ai_inference_status.text())
                if monitoring.is_enabled:
                    self.assertIn("PID 4242", window._diag_ocr_worker.text())
                else:
                    self.assertIn("stopped", window._diag_ocr_worker.text())

                # Switch to Activity page and emit observation_saved + classification_completed.
                window._sidebar.setCurrentRow(1)
                store.add_observation(
                    _obs(datetime(2026, 12, 20, 9, 0, tzinfo=tz), category="coding", duration=600.0)
                )
                gui_tid = threading.get_ident()
                gui_calls: list[str] = []
                orig_timeline = window._data.timeline

                def spy(d: date):
                    if threading.get_ident() == gui_tid:
                        gui_calls.append("timeline")
                    return orig_timeline(d)

                with patch.object(window._data, "timeline", side_effect=spy):
                    monitoring.is_enabled = True
                    monitoring.status_changed.emit(monitoring.health_snapshot())
                    monitoring.observation_saved.emit(
                        1,
                        _obs(datetime(2026, 12, 20, 9, 0, tzinfo=tz)),
                    )
                    intelligence.classification_completed.emit(1, object())
                    time.sleep(0.55)
                    self.assertTrue(
                        self._pump_until(
                            lambda: (
                                not window._worker_manager.is_refreshing
                                and window._act_timeline.rowCount() == 1
                            )
                        )
                    )

                self.assertEqual(gui_calls, [])
                self.assertEqual(window._sidebar.currentRow(), 1)
                self.assertIsNotNone(window._snapshot)
                assert window._snapshot is not None and window._snapshot.today is not None
                self.assertEqual(window._snapshot.today.productive_seconds, 600.0)
                self.assertEqual(window._snapshot.today.source, "live")
                self.assertEqual(window._act_productive._target_value, "10m")
                self.assertIn("PID 4242", window._diag_ocr_worker.text())
                self.assertIn("dropped 2", window._diag_queue.text())
                self.assertIn("crashes 1", window._diag_ocr_errors.text())
            finally:
                window.close()

    # 12. Empty and unavailable states
    def test_empty_database_and_unavailable_provider_show_no_fake_stats(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = ActivityStore(Path(directory) / "activity.sqlite3")
            store.initialize()
            today = date(2026, 12, 20)
            engine = AnalyticsEngine(store)
            self.assertIsNone(engine.get_today_analytics(today))
            snap = DashboardData(store).snapshot(today)
            self.assertIsNone(snap.today)
            self.assertEqual(snap.recent_days, [])

            window = DashboardWindow(
                DashboardData(store),
                today_provider=lambda: today,
                intelligence=_FakeIntelligence(),
                confirm=lambda _t, _m: True,
            )
            try:
                self.assertEqual(window._ov_productive._value_label.text(), "No data yet")
                self.assertIn("Unavailable", window._ai_status_badge.text())
            finally:
                window.close()

    # 13. Part 4 regression: partial retention expiry must prefer complete summary
    def test_partial_retention_expiry_prefers_complete_daily_summary(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = ActivityStore(Path(directory) / "activity.sqlite3")
            store.initialize()
            tz = datetime.now().astimezone().tzinfo
            day = date(2026, 12, 17)
            base = datetime(day.year, day.month, day.day, 10, 0, tzinfo=tz)

            full_obs = [
                _obs(base + timedelta(minutes=i * 5), category="coding", duration=300.0)
                for i in range(10)
            ] + [
                _obs(
                    base + timedelta(minutes=60),
                    category="unknown",
                    duration=600.0,
                    is_idle=True,
                    ocr_text=None,
                )
            ]
            summary = build_daily_summary(day, full_obs, base + timedelta(hours=12))
            store.commit_daily_summary(summary)

            # Simulate partial 24h expiry: only two late-day unknown rows remain.
            store.add_observation(
                _obs(base + timedelta(hours=10), category="unknown", duration=30.0)
            )
            store.add_observation(
                _obs(base + timedelta(hours=10, minutes=1), category="unknown", duration=30.0)
            )

            engine = AnalyticsEngine(store)
            resolved = engine.get_analytics_for_date(day)
            self.assertIsNotNone(resolved)
            assert resolved is not None
            self.assertEqual(resolved.total_active_seconds, 3000.0)
            self.assertEqual(resolved.productive_seconds, 3000.0)
            self.assertEqual(resolved.total_idle_seconds, 600.0)

            rolling = compute_rolling_history(store, day, days_back=7)
            self.assertEqual(len(rolling.days), 1)
            self.assertEqual(rolling.days[0].productive_seconds, 3000.0)

            snap = DashboardData(store).snapshot(day)
            self.assertIsNotNone(snap.today)
            assert snap.today is not None
            self.assertEqual(snap.today.productive_seconds, 3000.0)
            self.assertEqual(snap.today.source, "summary")

    # 14. Part 4 full wired workflow: monitor -> OCR subprocess -> DB -> AI -> dashboard
    def test_end_to_end_monitoring_to_dashboard_workflow(self) -> None:
        import numpy as np

        from paws_ai.monitoring.models import CapturedFrame, WindowContext
        from paws_ai.monitoring.ocr.processor import OCRProcessor
        from paws_ai.monitoring.ocr.worker import SubprocessOCRRecognizer
        from paws_ai.monitoring.pipeline import ActivityPipeline
        from paws_ai.monitoring.privacy.exclusions import ExclusionPolicy
        from paws_ai.monitoring.scheduler import CaptureScheduler
        from paws_ai.monitoring.service import ActivityMonitoringController
        from tests.integration.test_ocr_worker import _counting_factory

        class _Win:
            def get_active_window(self) -> WindowContext:
                return WindowContext(
                    application="Code.exe",
                    process_name="Code.exe",
                    window_title="main.py - Visual Studio Code",
                    bounds=(0, 0, 320, 120),
                )

        class _Idle:
            def idle_seconds(self) -> float:
                return 0.0

        class _Cap:
            def capture(self, _bounds) -> CapturedFrame:
                arr = np.full((120, 320, 4), 240, dtype=np.uint8)
                arr[:, :, 3] = 255
                return CapturedFrame(arr.tobytes(), 320, 120, 0, 0)

            def close(self) -> None:
                pass

        class _Chg:
            def has_significant_change(self, _frame: CapturedFrame) -> bool:
                return True

            def reset(self) -> None:
                pass

        with tempfile.TemporaryDirectory() as directory:
            db_path = Path(directory) / "e2e.sqlite3"
            store = ActivityStore(db_path)
            store.initialize()
            analytics = AnalyticsEngine(store)

            offline_provider = MagicMock()
            offline_provider.check_runtime.side_effect = LocalAIError("offline")
            offline_provider.chat_json.side_effect = LocalAIError("offline")
            offline_provider.cancel_current_request = MagicMock()

            intelligence = ActivityIntelligenceController(
                db_path,
                LocalAISettings(local_ai_enabled=True, model_name="qwen3:8b"),
                provider=offline_provider,
            )

            def pipeline_factory(_settings: Settings) -> ActivityPipeline:
                return ActivityPipeline(
                    window_provider=_Win(),
                    idle_detector=_Idle(),
                    capture=_Cap(),
                    change_detector=_Chg(),
                    ocr=OCRProcessor(
                        SubprocessOCRRecognizer(
                            recognizer_factory=_counting_factory,
                            startup_timeout_seconds=10.0,
                            ocr_timeout_seconds=10.0,
                        )
                    ),
                    exclusion_policy=ExclusionPolicy(),
                    scheduler=CaptureScheduler(0.15, 1.0, 1.0),
                )

            monitoring = ActivityMonitoringController(
                Settings(activity_database_path=db_path),
                pipeline_factory=pipeline_factory,
                summary_generator=build_summary_with_optional_ai(
                    offline_provider,
                    lambda: LocalAISettings(local_ai_enabled=True, model_name="qwen3:8b"),
                    analytics_engine=analytics,
                    fallback_to_local=True,
                ),
            )
            monitoring.observation_saved.connect(intelligence.submit_observation)
            monitoring.monitoring_changed.connect(intelligence.set_monitoring_enabled)

            today = datetime.now().astimezone().date()
            window = DashboardWindow(
                DashboardData(store),
                today_provider=lambda: today,
                monitoring=monitoring,
                intelligence=intelligence,
                confirm=lambda _t, _m: True,
            )
            try:
                window._sidebar.setCurrentRow(1)
                intelligence.start_background()
                monitoring.set_enabled(True)

                # Wait for real flow: capture -> spawn OCR -> DB -> classify -> dashboard
                self.assertTrue(
                    self._pump_until(
                        lambda: (
                            store.observation_count() >= 1
                            and any(
                                o.activity_category == "coding"
                                for o in store.observations_for_date(today)
                            )
                        ),
                        timeout=12.0,
                    )
                )
                time.sleep(0.55)
                self.assertTrue(
                    self._pump_until(
                        lambda: (
                            window._act_timeline.rowCount() >= 1
                            and window._snapshot is not None
                            and window._snapshot.today is not None
                            and window._snapshot.today.source == "live"
                            and window._snapshot.today.productive_seconds > 0
                        ),
                        timeout=8.0,
                    ),
                    msg=(
                        f"refreshing={window._worker_manager.is_refreshing} "
                        f"rows={window._act_timeline.rowCount()} "
                        f"today={window._snapshot.today if window._snapshot else None}"
                    ),
                )
                self.assertEqual(window._sidebar.currentRow(), 1)
                self.assertEqual(intelligence.inference_status.state, "unavailable")

                monitoring.set_enabled(False)
                self.assertTrue(
                    self._pump_until(lambda: not window._worker_manager.is_refreshing, timeout=5.0)
                )
                self.assertFalse(monitoring.is_enabled)
            finally:
                window.close()
                monitoring.shutdown(timeout_seconds=5.0)
                intelligence.shutdown(timeout_seconds=5.0)

            self.assertFalse(monitoring._thread.is_alive())
            self.assertFalse(intelligence._thread.is_alive())
            self.assertEqual(monitoring.health_snapshot().ocr_worker_state, "stopped")
            self.assertGreaterEqual(store.observation_count(), 1)


if __name__ == "__main__":
    unittest.main()
