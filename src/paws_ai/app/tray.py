import logging
from collections.abc import Callable

from PySide6.QtGui import QColor, QCursor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

logger = logging.getLogger(__name__)


def _make_icon(monitoring_enabled: bool = False) -> QIcon:
    pixmap = QPixmap(64, 64)
    pixmap.fill(QColor(0, 0, 0, 0))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor("#F3C98B"))
    painter.setPen(QColor("#5E443C"))
    painter.drawEllipse(7, 7, 50, 50)
    painter.setPen(QColor("#443331"))
    painter.drawPoint(24, 29)
    painter.drawPoint(40, 29)
    painter.setBrush(QColor("#33B86B" if monitoring_enabled else "#87919E"))
    painter.setPen(QColor("#FFFFFF"))
    painter.drawEllipse(43, 43, 15, 15)
    painter.end()
    return QIcon(pixmap)


class PetTray:
    def __init__(
        self,
        toggle_callback: Callable[[], None],
        movement_callback: Callable[[], None],
        quit_callback: Callable[[], None],
        monitoring_callback: Callable[[bool], None] | None = None,
        settings_callback: Callable[[], None] | None = None,
        intelligence_settings_callback: Callable[[], None] | None = None,
        dashboard_callback: Callable[[], None] | None = None,
    ) -> None:
        self._monitoring_enabled = False
        self.icon = QSystemTrayIcon(_make_icon())
        self.icon.setToolTip("PAWS AI - Local monitoring off")
        self.menu = QMenu()
        self.menu.addAction("Show / hide pet", toggle_callback)
        self.dashboard_action = self.menu.addAction(
            "Open dashboard...",
            dashboard_callback or (lambda: None),
        )
        self.dashboard_action.setEnabled(dashboard_callback is not None)
        self.menu.addSeparator()
        self.movement_action = self.menu.addAction("Pause movement", movement_callback)
        self.movement_action.setCheckable(True)
        self.movement_action.setChecked(False)
        self.settings_action = self.menu.addAction(
            "Pet settings...",
            settings_callback or (lambda: None),
        )
        self.settings_action.setEnabled(settings_callback is not None)
        self.intelligence_settings_action = self.menu.addAction(
            "Local AI settings...",
            intelligence_settings_callback or (lambda: None),
        )
        self.intelligence_settings_action.setEnabled(intelligence_settings_callback is not None)
        self.menu.addSeparator()
        self.monitoring_action = self.menu.addAction("Enable local monitoring")
        self.monitoring_action.setCheckable(True)
        self.monitoring_action.setChecked(False)
        self.monitoring_action.setEnabled(monitoring_callback is not None)
        connected = False
        if monitoring_callback is not None:

            def _on_monitoring_toggled(checked: bool) -> None:
                logger.info(
                    "tray monitoring_action toggled checked=%s",
                    str(bool(checked)).lower(),
                )
                try:
                    monitoring_callback(checked)
                except Exception as error:
                    logger.exception(
                        "tray monitoring_callback raised error_category=%s",
                        type(error).__name__,
                    )
                    raise

            self._on_monitoring_toggled = _on_monitoring_toggled
            self.monitoring_action.toggled.connect(self._on_monitoring_toggled)
            connected = True
        logger.info(
            "tray monitoring_action_init enabled=%s checked=%s signal_connected=%s",
            str(self.monitoring_action.isEnabled()).lower(),
            str(self.monitoring_action.isChecked()).lower(),
            str(connected).lower(),
        )
        self.menu.addSeparator()
        self.menu.addAction("Exit PAWS AI", quit_callback)
        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(self._on_activated)
        self._toggle_callback = toggle_callback

    def show(self) -> None:
        self.icon.show()

    def set_monitoring_enabled(self, enabled: bool) -> None:
        self._monitoring_enabled = enabled
        self.monitoring_action.blockSignals(True)
        self.monitoring_action.setChecked(enabled)
        self.monitoring_action.setText(
            "Pause local monitoring" if enabled else "Enable local monitoring"
        )
        self.monitoring_action.blockSignals(False)
        self.icon.setIcon(_make_icon(enabled))
        state = "active" if enabled else "off"
        self.icon.setToolTip(f"PAWS AI - Local monitoring {state}")

    def set_monitoring_available(self, available: bool) -> None:
        self.monitoring_action.setEnabled(available)

    def set_movement_available(self, available: bool) -> None:
        self.movement_action.setEnabled(available)

    def set_movement_enabled(self, enabled: bool) -> None:
        self.movement_action.blockSignals(True)
        self.movement_action.setChecked(self.movement_action.isEnabled() and not enabled)
        self.movement_action.blockSignals(False)

    def show_monitoring_error(self, message: str) -> None:
        if self.icon.isVisible():
            self.icon.showMessage(
                "PAWS AI monitoring",
                message,
                QSystemTrayIcon.MessageIcon.Warning,
                8000,
            )

    def show_intelligence_error(self, message: str) -> None:
        if self.icon.isVisible():
            self.icon.showMessage(
                "PAWS AI local intelligence",
                message,
                QSystemTrayIcon.MessageIcon.Warning,
                8000,
            )

    def show_pet_error(self, message: str) -> None:
        if self.icon.isVisible():
            self.icon.showMessage(
                "PAWS AI 3D Pet",
                message,
                QSystemTrayIcon.MessageIcon.Warning,
                8000,
            )

    def _on_activated(self, reason: object) -> None:
        reason_name = getattr(reason, "name", str(reason))
        logger.info("tray icon_activated reason=%s", reason_name)
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._toggle_callback()
        elif reason == QSystemTrayIcon.ActivationReason.Context and not self.menu.isVisible():
            self.menu.popup(QCursor.pos())
