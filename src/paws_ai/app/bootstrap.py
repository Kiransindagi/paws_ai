import contextlib
import ctypes
import logging
import os
import sys
import tempfile
from pathlib import Path

from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QMessageBox,
    QSystemTrayIcon,
    QWidget,
)

from paws_ai.app.hotkeys import GlobalHotkeys
from paws_ai.app.tray import PetTray
from paws_ai.core.config import Settings
from paws_ai.core.credentials import default_credential_store
from paws_ai.core.diagnostics import log_monitor_stage
from paws_ai.dashboard.data import DashboardData
from paws_ai.dashboard.window import DashboardWindow
from paws_ai.intelligence.analytics.engine import AnalyticsEngine
from paws_ai.intelligence.providers.ollama import OllamaProvider
from paws_ai.intelligence.providers.registry import (
    build_provider_manager,
    test_provider_connection,
)
from paws_ai.intelligence.service import ActivityIntelligenceController
from paws_ai.intelligence.settings import LocalAISettings, resolve_local_ai_settings
from paws_ai.intelligence.settings_dialog import LocalAISettingsDialog
from paws_ai.intelligence.settings_store import LocalAISettingsStore
from paws_ai.intelligence.summaries.builder import build_summary_with_optional_ai
from paws_ai.monitoring.privacy.settings import (
    PrivacySettingsStore,
    resolve_privacy_settings,
)
from paws_ai.monitoring.service import ActivityMonitoringController
from paws_ai.pet.preferences_store import PetPreferencesStore
from paws_ai.pet.settings_dialog import PetSettingsDialog
from paws_ai.pet.widget import PetWidget
from paws_ai.storage.database import ActivityStore
from paws_ai.storage.retention_settings import RetentionSettingsStore, resolve_retention_settings

logger = logging.getLogger(__name__)

_ERROR_ALREADY_EXISTS = 183
_DEFAULT_MUTEX_NAME = "Global\\PAWS_AI_SingleInstance_Mutex"


class SingleInstanceGuard:
    """Prevents duplicate PAWS AI instances (duplicate pet, renderer, and tray icons)."""

    def __init__(self, name: str = _DEFAULT_MUTEX_NAME) -> None:
        self._name = name
        self._mutex_handle: int | None = None
        self._lock_file: object | None = None
        self._acquired = False

    @property
    def acquired(self) -> bool:
        return self._acquired

    def acquire(self) -> bool:
        if self._acquired:
            return True
        if sys.platform == "win32":
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            handle = kernel32.CreateMutexW(None, False, self._name)
            if not handle:
                logger.warning("Could not create single-instance mutex %s.", self._name)
                return False
            last_error = ctypes.get_last_error()
            if last_error == _ERROR_ALREADY_EXISTS:
                kernel32.CloseHandle(handle)
                return False
            self._mutex_handle = int(handle)
            self._acquired = True
            return True

        lock_path = Path(tempfile.gettempdir()) / f"{self._name.replace(chr(92), '_')}.lock"
        try:
            import fcntl

            handle_file = lock_path.open("a+")
            fcntl.flock(handle_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            self._lock_file = handle_file
            self._acquired = True
            return True
        except OSError:
            return False

    def release(self) -> None:
        if not self._acquired:
            return
        self._acquired = False
        if sys.platform == "win32" and self._mutex_handle is not None:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.CloseHandle(self._mutex_handle)
            self._mutex_handle = None
        elif self._lock_file is not None:
            with contextlib.suppress(OSError):
                self._lock_file.close()  # type: ignore[attr-defined]
            self._lock_file = None


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    allow_multiple = os.getenv("PAWS_ALLOW_MULTIPLE_INSTANCES", "").strip().casefold() in {
        "1",
        "true",
        "yes",
    }
    instance_guard = SingleInstanceGuard()
    if not allow_multiple and not instance_guard.acquire():
        logger.info("Another PAWS AI instance is already running; exiting duplicate launch.")
        return 0
    try:
        return _run_app(instance_guard)
    finally:
        instance_guard.release()


def _run_app(_instance_guard: SingleInstanceGuard) -> int:
    from paws_ai.core.windows_console import suppress_windows_console_popups

    suppress_windows_console_popups()
    try:
        settings = Settings.from_environment()
    except (TypeError, ValueError):
        logger.exception("Invalid PAWS AI configuration.")
        return 2
    log_monitor_stage(
        logger,
        (
            "startup_monitoring_opt_in_enabled"
            if settings.monitoring_enabled
            else "startup_monitoring_opt_in_disabled"
        ),
        True,
    )

    app = QApplication(sys.argv)
    app.setOrganizationName("PAWS AI")
    app.setApplicationName("PAWS AI")
    app.setQuitOnLastWindowClosed(False)

    preferences_store = PetPreferencesStore()
    intelligence_settings_store = LocalAISettingsStore()
    retention_settings_store = RetentionSettingsStore()
    privacy_settings_store = PrivacySettingsStore()
    try:
        preferences = preferences_store.load()
        intelligence_preferences = resolve_local_ai_settings(
            settings,
            intelligence_settings_store.load(),
        )
    except OSError:
        logger.exception("Could not load persisted PAWS AI preferences.")
        QMessageBox.critical(
            None,
            "PAWS AI",
            "PAWS AI preferences could not be loaded. Check the application settings "
            "file and restart PAWS AI.",
        )
        return 2

    pet = PetWidget(
        settings.movement_speed,
        settings.movement_interval_ms,
        preferences,
    )

    credential_store = default_credential_store()
    try:
        ollama_provider = OllamaProvider(base_url=intelligence_preferences.ollama_base_url)
    except ValueError as error:
        logger.warning(
            "Invalid stored Ollama base URL; falling back to default endpoint: %s",
            error,
        )
        ollama_provider = OllamaProvider()
    provider_manager = build_provider_manager(
        intelligence_preferences,
        credential_store=credential_store,
        ollama_provider=ollama_provider,
    )
    intelligence = ActivityIntelligenceController(
        settings.activity_database_path,
        intelligence_preferences,
        provider=ollama_provider,
        provider_manager=provider_manager,
    )
    monitoring_settings = resolve_retention_settings(settings, retention_settings_store.load())
    from paws_ai.intelligence.memory.service import SemanticMemoryService

    analytics_store = ActivityStore(settings.activity_database_path)
    try:
        from paws_ai.intelligence.classification.classifier import ActivityClassifier

        backfilled = analytics_store.reclassify_unknown_observations(
            ActivityClassifier().classify_rules
        )
        if backfilled:
            logger.info("Reclassified %d historical unknown observation(s).", backfilled)
    except Exception:
        logger.warning("Could not backfill historical unknown observations.", exc_info=True)
    analytics_engine = AnalyticsEngine(analytics_store)
    memory_service = SemanticMemoryService(
        ActivityStore(settings.activity_database_path),
        get_preferences=lambda: resolve_local_ai_settings(
            settings,
            intelligence_settings_store.load(),
        ),
        provider_manager=provider_manager,
        sensitive_terms=settings.sensitive_title_terms,
        excluded_processes=settings.excluded_processes,
    )

    def _cancel_active_summary_requests() -> None:
        provider_manager.cancel_current_request()
        ollama_provider.cancel_current_request()

    monitoring = ActivityMonitoringController(
        monitoring_settings,
        summary_generator=build_summary_with_optional_ai(
            intelligence.provider_manager or intelligence.provider,
            lambda: resolve_local_ai_settings(
                settings,
                intelligence_settings_store.load(),
            ),
            analytics_engine=analytics_engine,
            memory_service=memory_service,
        ),
        cancel_active_work=_cancel_active_summary_requests,
        privacy_settings_provider=lambda: resolve_privacy_settings(
            settings,
            privacy_settings_store.load(),
        ),
    )
    monitoring.observation_saved.connect(intelligence.submit_observation)
    monitoring.monitoring_changed.connect(intelligence.set_monitoring_enabled)
    intelligence.pet_event_requested.connect(pet.dispatch_pet_event)

    def _dialog_parent() -> QWidget | None:
        existing = dashboard_holder["window"]
        if existing is not None and existing.isVisible():
            return existing
        return None

    def show_pet_settings() -> None:
        dialog = PetSettingsDialog(preferences_store.load(), _dialog_parent())
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        updated_preferences = dialog.preferences()
        try:
            preferences_store.save(updated_preferences)
        except OSError:
            logger.exception("Could not save pet preferences.")
            QMessageBox.warning(
                _dialog_parent(),
                "PAWS AI settings",
                "The pet settings could not be saved. Check that the application "
                "settings file is writable.",
            )
            return
        pet.apply_preferences(updated_preferences)
        if settings.pet_enabled and updated_preferences.pet_enabled:
            pet.request_show_when_ready()
        else:
            pet.setVisible(False)
        tray.set_movement_available(updated_preferences.autonomous_behavior_enabled)
        tray.set_movement_enabled(pet.movement_enabled)

    def show_local_ai_settings() -> None:
        from paws_ai.intelligence.providers.registry import ProviderStatusReport

        dialog_holder: dict[str, LocalAISettingsDialog | None] = {"dialog": None}

        class _DialogOverlayCredentialStore:
            """Use unsaved API key typed into the dialog during Test Connection only."""

            def get(self, provider_id: str) -> str | None:
                dlg = dialog_holder["dialog"]
                if dlg is not None:
                    snap_provider, typed, clear_req = dlg._pending_test_key
                    if provider_id == snap_provider:
                        if typed:
                            return typed
                        if clear_req:
                            return None
                return credential_store.get(provider_id)

            def set(self, provider_id: str, secret: str) -> None:
                credential_store.set(provider_id, secret)

            def delete(self, provider_id: str) -> None:
                credential_store.delete(provider_id)

        def _test_connection(candidate: LocalAISettings) -> ProviderStatusReport:
            temp_manager = build_provider_manager(
                candidate,
                credential_store=_DialogOverlayCredentialStore(),
            )
            return test_provider_connection(
                temp_manager,
                candidate.provider_id,
                model_name=candidate.model_name,
            )

        dialog = LocalAISettingsDialog(
            intelligence_settings_store.load(),
            intelligence.runtime_status,
            _dialog_parent(),
            credential_store=credential_store,
            connection_tester=_test_connection,
        )
        dialog_holder["dialog"] = dialog
        intelligence.runtime_status_changed.connect(dialog.update_runtime_status)
        try:
            intelligence.refresh_runtime()
            accepted = dialog.exec() == QDialog.DialogCode.Accepted
        finally:
            with contextlib.suppress(RuntimeError, TypeError):
                intelligence.runtime_status_changed.disconnect(dialog.update_runtime_status)
        if not accepted:
            return
        cred_ok, cred_message = dialog.apply_credential_changes()
        if not cred_ok:
            QMessageBox.warning(_dialog_parent(), "AI provider settings", cred_message)
            return
        updated_preferences: LocalAISettings = dialog.preferences()
        try:
            intelligence_settings_store.save(updated_preferences)
        except OSError:
            logger.exception("Could not save AI provider settings.")
            QMessageBox.warning(
                _dialog_parent(),
                "AI provider settings",
                "The AI provider settings could not be saved. Check that the "
                "application settings file is writable.",
            )
            return
        intelligence.update_preferences(updated_preferences)
        intelligence.refresh_runtime()

    dashboard_holder: dict[str, DashboardWindow | None] = {"window": None}

    def show_dashboard() -> None:
        window = dashboard_holder["window"]
        if window is None:
            window = DashboardWindow(
                DashboardData(
                    ActivityStore(settings.activity_database_path),
                    memory_service=memory_service,
                ),
                monitoring=monitoring,
                intelligence=intelligence,
                pet=pet,
                memory_service=memory_service,
                preferences_store=preferences_store,
                intelligence_store=intelligence_settings_store,
                retention_store=retention_settings_store,
                privacy_store=privacy_settings_store,
                open_ai_settings=show_local_ai_settings,
                detail_retention_hours=settings.detail_retention_hours,
                summary_retention_days=settings.summary_retention_days,
                excluded_processes=settings.excluded_processes,
                sensitive_title_terms=settings.sensitive_title_terms,
            )
            dashboard_holder["window"] = window
        window.refresh()
        window.show()
        window.raise_()
        window.activateWindow()

    def _toggle_pet() -> None:
        pet.toggle_visibility()

    tray = PetTray(
        toggle_callback=_toggle_pet,
        movement_callback=lambda: pet.set_movement_enabled(not pet.movement_enabled),
        quit_callback=app.quit,
        monitoring_callback=monitoring.set_enabled,
        settings_callback=show_pet_settings,
        intelligence_settings_callback=show_local_ai_settings,
        dashboard_callback=show_dashboard,
    )
    tray.set_movement_available(preferences.autonomous_behavior_enabled)
    tray_available = QSystemTrayIcon.isSystemTrayAvailable()
    log_monitor_stage(
        logger,
        "system_tray_available",
        tray_available,
        error_category="none" if tray_available else "unavailable",
    )
    if tray_available:
        tray.show()
    else:
        tray.set_monitoring_available(False)
        logger.warning("System tray is unavailable; activity monitoring will remain disabled.")
    pet.renderer_failed.connect(tray.show_pet_error)
    if settings.pet_enabled and preferences.pet_enabled:
        pet.request_show_when_ready()
    else:
        logger.info("3D desktop pet disabled on startup by configuration.")
    monitoring.monitoring_changed.connect(tray.set_monitoring_enabled)
    monitoring.error_occurred.connect(tray.show_monitoring_error)
    intelligence.error_occurred.connect(tray.show_intelligence_error)

    hotkeys = GlobalHotkeys(settings)
    shutdown_done = {"value": False}

    def _shutdown_all() -> None:
        if shutdown_done["value"]:
            return
        shutdown_done["value"] = True
        hotkeys.stop()
        dash = dashboard_holder["window"]
        if dash is not None:
            dash.close()
            dash._worker_manager.shutdown()
        pet.close()
        tray.icon.hide()
        intelligence.shutdown()
        monitoring.shutdown()
        memory_service.shutdown()

    app.aboutToQuit.connect(_shutdown_all)
    monitoring.start_background()
    intelligence.start_background()
    if settings.monitoring_enabled:
        if tray_available:
            monitoring.set_enabled(True)
        else:
            logger.warning(
                "PAWS_MONITORING_ENABLED was ignored because no visible tray "
                "indicator is available."
            )
            QMessageBox.warning(
                None,
                "PAWS AI",
                "Local monitoring was not started because a visible system tray "
                "indicator is unavailable.",
            )

    hotkeys.connect(
        toggle_callback=_toggle_pet,
        quit_callback=app.quit,
    )
    try:
        hotkeys.start()
    except Exception as error:
        _shutdown_all()
        QMessageBox.critical(
            None,
            "PAWS AI",
            f"Could not register global hotkeys.\n\n{error}",
        )
        return 1

    logger.info(
        "PAWS AI started. Toggle: %s; quit: %s",
        settings.toggle_hotkey,
        settings.quit_hotkey,
    )
    try:
        return app.exec()
    finally:
        _shutdown_all()
