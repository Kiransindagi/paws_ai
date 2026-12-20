import logging
import sys

from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QMessageBox,
    QSystemTrayIcon,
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
from paws_ai.monitoring.service import ActivityMonitoringController
from paws_ai.pet.preferences_store import PetPreferencesStore
from paws_ai.pet.settings_dialog import PetSettingsDialog
from paws_ai.pet.widget import PetWidget
from paws_ai.storage.database import ActivityStore
from paws_ai.storage.retention_settings import RetentionSettingsStore, resolve_retention_settings

logger = logging.getLogger(__name__)


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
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
    pet.show()
    app.aboutToQuit.connect(pet.close)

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

    analytics_engine = AnalyticsEngine(ActivityStore(settings.activity_database_path))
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
    )
    monitoring.observation_saved.connect(intelligence.submit_observation)
    monitoring.monitoring_changed.connect(intelligence.set_monitoring_enabled)
    intelligence.pet_event_requested.connect(pet.dispatch_pet_event)

    def show_pet_settings() -> None:
        dialog = PetSettingsDialog(preferences_store.load(), pet)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        updated_preferences = dialog.preferences()
        try:
            preferences_store.save(updated_preferences)
        except OSError:
            logger.exception("Could not save pet preferences.")
            QMessageBox.warning(
                pet,
                "PAWS AI settings",
                "The pet settings could not be saved. Check that the application "
                "settings file is writable.",
            )
            return
        pet.apply_preferences(updated_preferences)
        tray.set_movement_available(
            updated_preferences.autonomous_behavior_enabled
        )
        tray.set_movement_enabled(pet.movement_enabled)

    def show_local_ai_settings() -> None:
        from paws_ai.intelligence.providers.registry import ProviderStatusReport

        def _test_connection(candidate: LocalAISettings) -> ProviderStatusReport:
            temp_manager = build_provider_manager(
                candidate,
                credential_store=credential_store,
            )
            return test_provider_connection(
                temp_manager,
                candidate.provider_id,
                model_name=candidate.model_name,
            )

        dialog = LocalAISettingsDialog(
            intelligence_settings_store.load(),
            intelligence.runtime_status,
            pet,
            credential_store=credential_store,
            connection_tester=_test_connection,
        )
        intelligence.runtime_status_changed.connect(dialog.update_runtime_status)
        intelligence.refresh_runtime()
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        cred_ok, cred_message = dialog.apply_credential_changes()
        if not cred_ok:
            QMessageBox.warning(pet, "AI provider settings", cred_message)
            return
        updated_preferences: LocalAISettings = dialog.preferences()
        try:
            intelligence_settings_store.save(updated_preferences)
        except OSError:
            logger.exception("Could not save AI provider settings.")
            QMessageBox.warning(
                pet,
                "AI provider settings",
                "The AI provider settings could not be saved. Check that the "
                "application settings file is writable.",
            )
            return
        intelligence.update_preferences(updated_preferences)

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
                open_ai_settings=show_local_ai_settings,
                detail_retention_hours=settings.detail_retention_hours,
                summary_retention_days=settings.summary_retention_days,
                excluded_processes=settings.excluded_processes,
                sensitive_title_terms=settings.sensitive_title_terms,
            )
            dashboard_holder["window"] = window
            app.aboutToQuit.connect(window._worker_manager.shutdown)
        window.refresh()
        window.show()
        window.raise_()
        window.activateWindow()

    tray = PetTray(
        toggle_callback=lambda: pet.setVisible(not pet.isVisible()),
        movement_callback=lambda: pet.set_movement_enabled(
            not pet.movement_enabled
        ),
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
        logger.warning(
            "System tray is unavailable; activity monitoring will remain disabled."
        )
    monitoring.monitoring_changed.connect(tray.set_monitoring_enabled)
    monitoring.error_occurred.connect(tray.show_monitoring_error)
    intelligence.error_occurred.connect(tray.show_intelligence_error)
    app.aboutToQuit.connect(intelligence.shutdown)
    app.aboutToQuit.connect(monitoring.shutdown)
    app.aboutToQuit.connect(memory_service.shutdown)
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

    hotkeys = GlobalHotkeys(settings)
    hotkeys.connect(
        toggle_callback=lambda: pet.setVisible(not pet.isVisible()),
        quit_callback=app.quit,
    )
    try:
        hotkeys.start()
    except Exception as error:
        monitoring.shutdown()
        intelligence.shutdown()
        pet.close()
        QMessageBox.critical(
            None,
            "PAWS AI",
            f"Could not register global hotkeys.\n\n{error}",
        )
        return 1
    app.aboutToQuit.connect(hotkeys.stop)

    logger.info(
        "PAWS AI started. Toggle: %s; quit: %s",
        settings.toggle_hotkey,
        settings.quit_hotkey,
    )
    return app.exec()
