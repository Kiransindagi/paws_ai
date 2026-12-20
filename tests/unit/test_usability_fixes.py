"""Regression tests for real-world usability, flicker, hang, and edit-overwrite fixes."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings, Qt, Signal
from PySide6.QtWidgets import QApplication, QWidget

from paws_ai.core.windows_console import (
    apply_hidden_console_kwargs,
    suppress_windows_console_popups,
)
from paws_ai.dashboard.data import DashboardData
from paws_ai.dashboard.goals import DailyGoalStore
from paws_ai.dashboard.window import DashboardWindow
from paws_ai.intelligence.providers.base import ModelInfo
from paws_ai.intelligence.providers.ollama import LocalModel, RuntimeStatus
from paws_ai.intelligence.providers.openai_compat import is_local_endpoint_url
from paws_ai.intelligence.providers.registry import ProviderStatusReport, build_provider_manager
from paws_ai.intelligence.providers.resources import (
    HardwareSnapshot,
    assess_local_model_suitability,
)
from paws_ai.intelligence.service import ActivityIntelligenceController
from paws_ai.intelligence.settings import LocalAISettings
from paws_ai.intelligence.settings_dialog import LocalAISettingsDialog
from paws_ai.monitoring.browser.uia import _SKIP_SUBTREE_CONTROL_TYPES, _UIAutomationSession
from paws_ai.monitoring.privacy.settings import PrivacySettings, PrivacySettingsStore
from paws_ai.pet.preferences import PetPreferences
from paws_ai.pet.preferences_store import PetPreferencesStore
from paws_ai.pet.rendering.renderer import PetModelView
from paws_ai.pet.widget import PetWidget
from paws_ai.storage.database import ActivityStore


class _UnloadedStubModelView(QWidget):
    model_loaded = Signal()
    model_failed = Signal(str)

    def __init__(self, model_path: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.model_path = model_path
        self.is_model_loaded = False
        self.animation_enabled = False
        self.shutdown_called = False

    def set_pose(self, *_args: object, **_kwargs: object) -> None:
        return None

    def set_animation_enabled(self, enabled: bool) -> None:
        self.animation_enabled = enabled

    def shutdown(self) -> None:
        self.shutdown_called = True

    def finish_loading(self) -> None:
        self.is_model_loaded = True
        self.model_loaded.emit()


class UsabilityFixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_pet_widget_hidden_timers_inactive_and_set_visible_waits_for_model(self) -> None:
        with patch("paws_ai.pet.widget.PetModelView", _UnloadedStubModelView):
            pet = PetWidget(85.0, 16)
            try:
                self.assertFalse(pet._movement_timer.isActive())
                self.assertFalse(pet._animation_timer.isActive())
                self.assertTrue(pet.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating))

                pet.setVisible(True)
                self.assertFalse(pet.isVisible(), "Blank transparent window must not show early")
                self.assertTrue(pet.desired_visible)

                pet._renderer.finish_loading()
                self.app.processEvents()
                self.assertTrue(pet.isVisible())
                self.assertTrue(pet._movement_timer.isActive())
                self.assertTrue(pet._animation_timer.isActive())
            finally:
                pet.close()
                pet.deleteLater()
                self.app.processEvents()

    def test_pet_model_view_deduplicates_unchanged_pose_js(self) -> None:
        page = SimpleNamespace(runJavaScript=Mock())
        view = SimpleNamespace(
            _page_loaded=True,
            _latest_pose=(0.0, 0.0, 0.0),
            _latest_behavior="idle",
            _latest_look_x=0.0,
            _last_sent_pose_key=None,
            page=lambda: page,
        )
        view._send_pose = lambda: PetModelView._send_pose(view)

        PetModelView.set_pose(view, 1.001, 2.001, 3.01, "idle", 0.251)
        PetModelView.set_pose(view, 1.002, 2.002, 3.02, "idle", 0.252)
        self.assertEqual(page.runJavaScript.call_count, 1)

        PetModelView.set_pose(view, 1.5, 2.0, 3.0, "walking", 0.25)
        self.assertEqual(page.runJavaScript.call_count, 2)

    def test_local_ai_test_connection_runs_async_without_blocking_gui(self) -> None:
        started = threading.Event()
        release = threading.Event()

        def _slow_tester(_prefs: LocalAISettings) -> ProviderStatusReport:
            started.set()
            release.wait(timeout=2.0)
            return ProviderStatusReport(
                provider_id="ollama",
                status="connected",
                headline="Connected",
                detail="6 models ready",
            )

        dlg = LocalAISettingsDialog(
            LocalAISettings(),
            RuntimeStatus(available=False),
            connection_tester=_slow_tester,
        )
        try:
            dlg._on_test_connection()
            self.assertTrue(started.wait(timeout=1.0))
            self.assertFalse(dlg.test_connection_button.isEnabled())
            self.assertEqual(dlg.connection_status.text(), "Testing connection...")

            release.set()
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline and not dlg.test_connection_button.isEnabled():
                self.app.processEvents()
                time.sleep(0.01)

            self.assertTrue(dlg.test_connection_button.isEnabled())
            self.assertEqual(dlg.connection_status.text(), "Connected: 6 models ready")
        finally:
            release.set()
            dlg.close()

    def test_dashboard_close_reopen_resumes_workers_and_preserves_unsaved_edits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = ActivityStore(root / "activity.sqlite3")
            store.initialize()
            goals = DailyGoalStore(QSettings(str(root / "goals.ini"), QSettings.Format.IniFormat))
            pref_store = PetPreferencesStore(
                QSettings(str(root / "pet.ini"), QSettings.Format.IniFormat)
            )
            priv_store = PrivacySettingsStore(
                QSettings(str(root / "priv.ini"), QSettings.Format.IniFormat)
            )
            pref_store.save(PetPreferences(sleep_enabled=True))
            priv_store.save(
                PrivacySettings(
                    excluded_processes=("keepass.exe",),
                    excluded_domains=("bank.example",),
                )
            )

            win = DashboardWindow(
                DashboardData(store),
                goal_store=goals,
                preferences_store=pref_store,
                privacy_store=priv_store,
                confirm=lambda _t, _m: True,
            )
            try:
                # Initial load populates both forms.
                self.assertEqual(win._privacy_page.excl_apps_input.text(), "keepass.exe")
                self.assertEqual(win._privacy_page.excl_domains_input.text(), "bank.example")
                self.assertTrue(win._pet_sleep.isChecked())

                # Simulate user editing unsaved settings while live updates arrive.
                win._privacy_page.excl_apps_input.setText("keepass.exe, signal.exe")
                win._privacy_page.excl_domains_input.setText("bank.example, private.org")
                win._pet_sleep.setChecked(False)

                win._render_all(win._selected_date)

                self.assertEqual(
                    win._privacy_page.excl_apps_input.text(),
                    "keepass.exe, signal.exe",
                )
                self.assertEqual(
                    win._privacy_page.excl_domains_input.text(),
                    "bank.example, private.org",
                )
                self.assertFalse(win._pet_sleep.isChecked())

                # Closing shuts down worker manager; reopening resumes it.
                win.close()
                self.assertTrue(win._worker_manager._shutting_down)
                win.show()
                self.app.processEvents()
                self.assertFalse(win._worker_manager._shutting_down)
            finally:
                win.close()

    def test_uia_skip_control_types_include_document_and_large_containers(self) -> None:
        # 50030 = UIA_DocumentControlTypeId (web page DOM root)
        self.assertIn(50030, _SKIP_SUBTREE_CONTROL_TYPES)
        self.assertTrue(hasattr(_UIAutomationSession, "_direct_children"))
        self.assertTrue(hasattr(_UIAutomationSession, "_element_control_type"))

    def test_gpu_vram_allows_model_with_low_host_ram_headroom(self) -> None:
        # Mirrors RTX 3050 (3.87 GiB free VRAM) with ~0.95 GiB free system RAM.
        hw = HardwareSnapshot(
            total_ram_bytes=16 * 1024**3,
            available_ram_bytes=int(0.95 * 1024**3),
            gpu_available=True,
            gpu_name="NVIDIA GeForce RTX 3050 Laptop GPU",
            gpu_total_vram_bytes=4 * 1024**3,
            gpu_free_vram_bytes=int(3.87 * 1024**3),
        )
        small_model = ModelInfo(name="qwen3:1.7b", size_bytes=int(1.4 * 1024**3), local=True)
        res = assess_local_model_suitability(small_model, hw)
        self.assertTrue(res.eligible)
        self.assertTrue(res.using_gpu)
        self.assertEqual(res.reason_code, "ok_gpu")

    def test_already_loaded_ollama_model_is_ready_even_with_low_ram(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ctrl = ActivityIntelligenceController(
                Path(tmp) / "activity.sqlite3",
                LocalAISettings(local_ai_enabled=True, provider_id="ollama", model_name="qwen3:8b"),
                memory_probe=lambda: 256 * 1024**2,
            )
            status = RuntimeStatus(
                available=True,
                version="0.6.0",
                models=(LocalModel(name="qwen3:8b", size_bytes=5 * 1024**3),),
                loaded_models=(LocalModel(name="qwen3:8b", size_bytes=5 * 1024**3),),
            )
            ctrl._sync_inference_readiness(ctrl._preferences, status)
            self.assertEqual(ctrl.inference_status.state, "ready")
            self.assertTrue(ctrl.inference_status.model_loaded)

    def test_update_preferences_requests_immediate_runtime_refresh(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ctrl = ActivityIntelligenceController(
                Path(tmp) / "activity.sqlite3",
                LocalAISettings(local_ai_enabled=False, provider_id="ollama"),
            )
            self.assertFalse(ctrl._refresh_requested.is_set())
            ctrl.update_preferences(
                LocalAISettings(
                    local_ai_enabled=True,
                    provider_id="groq",
                    model_name="llama-3.1-8b-instant",
                )
            )
            self.assertTrue(ctrl._refresh_requested.is_set())

    def test_remote_custom_url_is_treated_as_cloud_provider(self) -> None:
        self.assertTrue(is_local_endpoint_url("http://127.0.0.1:8000/v1"))
        self.assertTrue(is_local_endpoint_url("http://localhost:11434"))
        self.assertFalse(is_local_endpoint_url("https://api.groq.com/openai/v1"))
        self.assertFalse(is_local_endpoint_url("https://openrouter.ai/api/v1"))
        manager = build_provider_manager(
            LocalAISettings(
                provider_id="custom",
                custom_base_url="https://api.groq.com/openai/v1",
                custom_local_execution=True,
            )
        )
        custom = manager.get_provider("custom")
        assert custom is not None
        self.assertFalse(custom.capabilities.local_execution)
        self.assertTrue(custom.capabilities.requires_api_key)

    def test_dialog_switches_default_model_snapshots_key_and_populates_models(self) -> None:
        def _fake_tester(_prefs: LocalAISettings) -> ProviderStatusReport:
            return ProviderStatusReport(
                provider_id="groq",
                status="connected",
                headline="Connected",
                detail="2 models ready",
                models=(
                    ModelInfo(name="llama-3.1-8b-instant", local=False),
                    ModelInfo(name="llama-3.3-70b-versatile", local=False),
                ),
            )

        dlg = LocalAISettingsDialog(
            LocalAISettings(provider_id="ollama", model_name="qwen3:8b"),
            RuntimeStatus(available=False),
            connection_tester=_fake_tester,
        )
        try:
            idx = dlg.provider.findData("groq")
            self.assertGreaterEqual(idx, 0)
            dlg.provider.setCurrentIndex(idx)
            self.assertEqual(dlg.model.currentText(), "llama-3.1-8b-instant")
            self.assertIn("Cloud consent", dlg.connection_status.text())

            dlg.api_key.setText("gsk_unsaved_test_key")
            dlg._on_test_connection()
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline and not dlg.test_connection_button.isEnabled():
                self.app.processEvents()
                time.sleep(0.01)

            self.assertEqual(dlg._pending_test_key, ("groq", "gsk_unsaved_test_key", False))
            self.assertEqual(dlg.model.count(), 2)
            self.assertEqual(dlg.model.itemData(1), "llama-3.3-70b-versatile")
        finally:
            dlg.close()

    @unittest.skipUnless(sys.platform == "win32", "Windows-only console suppression check")
    def test_windows_console_popup_suppressor_and_pet_no_shadow(self) -> None:
        patched = apply_hidden_console_kwargs({})
        self.assertTrue(bool(patched["creationflags"] & subprocess.CREATE_NO_WINDOW))
        self.assertTrue(bool(patched["startupinfo"].dwFlags & subprocess.STARTF_USESHOWWINDOW))
        self.assertEqual(patched["startupinfo"].wShowWindow, subprocess.SW_HIDE)

        # Explicit CREATE_NEW_CONSOLE is preserved untouched.
        explicit = apply_hidden_console_kwargs({"creationflags": subprocess.CREATE_NEW_CONSOLE})
        self.assertEqual(explicit["creationflags"], subprocess.CREATE_NEW_CONSOLE)
        self.assertNotIn("startupinfo", explicit)

        # Idempotent patch.
        suppress_windows_console_popups()
        first_init = subprocess.Popen.__init__
        suppress_windows_console_popups()
        self.assertIs(subprocess.Popen.__init__, first_init)

        with patch("paws_ai.pet.widget.PetModelView", _UnloadedStubModelView):
            pet = PetWidget(85.0, 16)
            try:
                self.assertTrue(bool(pet.windowFlags() & Qt.WindowType.NoDropShadowWindowHint))
            finally:
                pet.close()
                pet.deleteLater()
                self.app.processEvents()

    def test_hybrid_gpu_ram_offload_assessment(self) -> None:
        hw_fit = HardwareSnapshot(
            total_ram_bytes=16 * 1024**3,
            available_ram_bytes=int(3.0 * 1024**3),
            gpu_available=True,
            gpu_name="RTX 3050",
            gpu_total_vram_bytes=4 * 1024**3,
            gpu_free_vram_bytes=int(3.87 * 1024**3),
        )
        model_8b = ModelInfo(name="qwen3:8b", size_bytes=int(4.87 * 1024**3), local=True)
        res_fit = assess_local_model_suitability(model_8b, hw_fit)
        self.assertTrue(res_fit.eligible)
        self.assertTrue(res_fit.using_gpu)
        self.assertEqual(res_fit.reason_code, "ok_gpu_hybrid")

        hw_tight = HardwareSnapshot(
            total_ram_bytes=16 * 1024**3,
            available_ram_bytes=int(1.4 * 1024**3),
            gpu_available=True,
            gpu_name="RTX 3050",
            gpu_total_vram_bytes=4 * 1024**3,
            gpu_free_vram_bytes=int(3.87 * 1024**3),
        )
        res_tight = assess_local_model_suitability(model_8b, hw_tight)
        self.assertFalse(res_tight.eligible)
        self.assertEqual(res_tight.reason_code, "insufficient_memory")
        self.assertIn("free VRAM", res_tight.reason)

    def test_ollama_auto_fallback_to_largest_fitting_model(self) -> None:
        from datetime import UTC, datetime

        from paws_ai.intelligence.models import ActivityCategory, ActivityClassification
        from paws_ai.monitoring.models import ActivityObservation

        called_models: list[str] = []

        class _FakeOllama:
            def cancel_current_request(self) -> None:
                return None

            def chat_json(self, model: str, *_args: object, **_kwargs: object) -> object:
                called_models.append(model)
                return SimpleNamespace(
                    result={
                        "category": "learning",
                        "confidence": 0.9,
                        "reason": "tutorial",
                        "evidence": {"window_title": True, "ocr_text": False},
                    },
                    latency_seconds=0.1,
                )

        with tempfile.TemporaryDirectory() as tmp:
            ctrl = ActivityIntelligenceController(
                Path(tmp) / "activity.sqlite3",
                LocalAISettings(local_ai_enabled=True, provider_id="ollama", model_name="qwen3:8b"),
                provider=_FakeOllama(),  # type: ignore[arg-type]
                memory_probe=lambda: int(1.8 * 1024**3),
            )
            status = RuntimeStatus(
                available=True,
                version="0.33.3",
                models=(
                    LocalModel(name="qwen3:8b", size_bytes=int(4.87 * 1024**3)),
                    LocalModel(name="qwen3:0.6b", size_bytes=int(0.49 * 1024**3)),
                ),
            )
            ctrl._runtime_status = status
            ctrl._sync_inference_readiness(ctrl._preferences, status)
            self.assertEqual(ctrl.inference_status.state, "ready")
            self.assertEqual(ctrl.inference_status.model_name, "qwen3:0.6b")

            obs = ActivityObservation(
                observed_at=datetime(2026, 12, 20, 10, 0, tzinfo=UTC),
                application="Microsoft Edge",
                process_name="msedge.exe",
                window_title="Unknown Tab",
                ocr_text=None,
            )
            fallback = ActivityClassification(
                category=ActivityCategory.UNKNOWN,
                confidence=0.1,
                source=SimpleNamespace(value="rules"),  # type: ignore[arg-type]
                reason="insufficient",
            )
            ctrl._try_local_model(obs, fallback, ctrl._preferences, 0)
            self.assertEqual(called_models, ["qwen3:0.6b"])

    def test_instagram_classification_and_clean_dashboard_badges(self) -> None:
        from datetime import UTC, datetime

        from paws_ai.dashboard.components.cards import DarkFocusCard
        from paws_ai.dashboard.data import FocusSessionState
        from paws_ai.intelligence.classification.context import classify_with_context
        from paws_ai.intelligence.models import ActivityCategory
        from paws_ai.monitoring.models import ActivityObservation

        obs = ActivityObservation(
            observed_at=datetime(2026, 12, 20, 12, 0, tzinfo=UTC),
            application="Microsoft Edge",
            process_name="msedge.exe",
            window_title="Instagram — Personal - Microsoft Edge",
            ocr_text=None,
        )
        result = classify_with_context(obs)
        assert result is not None
        self.assertEqual(result.category, ActivityCategory.SOCIAL_MEDIA)
        self.assertEqual(result.domain, "instagram.com")
        self.assertEqual(result.activity_label, "Instagram — Social media")

        card = DarkFocusCard()
        try:
            card.set_state(
                FocusSessionState(
                    active_application="Microsoft Edge",
                    category="social_media",
                    category_label="Social Media",
                    session_seconds=120.0,
                    context_switches=1,
                    continuity_label="Active",
                    is_idle=False,
                    has_data=True,
                    current_website="instagram.com",
                    current_activity="Instagram — Social media",
                )
            )
            self.assertEqual(card._app_code.text(), "INSTAGRAM")
            self.assertEqual(card._app_full.text(), "Instagram (Microsoft Edge)")
            self.assertEqual(card._cat_code.text(), "SOCIAL")

            card.set_state(
                FocusSessionState(
                    active_application="Microsoft Edge",
                    category="communication",
                    category_label="Communication",
                    session_seconds=60.0,
                    context_switches=0,
                    continuity_label="Active",
                    is_idle=False,
                    has_data=True,
                )
            )
            self.assertEqual(card._app_code.text(), "EDGE")
            self.assertEqual(card._cat_code.text(), "COMMS")

            card.set_state(
                FocusSessionState(
                    active_application="Antigravity IDE",
                    category="administration",
                    category_label="Administration",
                    session_seconds=60.0,
                    context_switches=0,
                    continuity_label="Active",
                    is_idle=False,
                    has_data=True,
                )
            )
            self.assertEqual(card._app_code.text(), "IDE")
            self.assertEqual(card._cat_code.text(), "ADMIN")

            card.set_state(
                FocusSessionState(
                    active_application="Microsoft Edge",
                    category="entertainment",
                    category_label="Entertainment",
                    session_seconds=60.0,
                    context_switches=0,
                    continuity_label="Active",
                    is_idle=False,
                    has_data=True,
                )
            )
            self.assertEqual(card._cat_code.text(), "MEDIA")
        finally:
            card.close()


if __name__ == "__main__":
    unittest.main()
