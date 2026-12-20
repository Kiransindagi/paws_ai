import logging

from pynput import keyboard
from PySide6.QtCore import QObject, Signal

from paws_ai.core.config import Settings

logger = logging.getLogger(__name__)


class _HotkeySignals(QObject):
    toggle_requested = Signal()
    quit_requested = Signal()


class GlobalHotkeys:
    """Run global keyboard shortcuts and forward them safely to the Qt thread."""

    def __init__(self, settings: Settings) -> None:
        self._signals = _HotkeySignals()
        self._listener = keyboard.GlobalHotKeys(
            {
                settings.toggle_hotkey: self._signals.toggle_requested.emit,
                settings.quit_hotkey: self._signals.quit_requested.emit,
            }
        )

    def connect(self, toggle_callback: object, quit_callback: object) -> None:
        self._signals.toggle_requested.connect(toggle_callback)
        self._signals.quit_requested.connect(quit_callback)

    def start(self) -> None:
        try:
            self._listener.start()
        except Exception:
            logger.exception("Could not start the global hotkey listener.")
            raise

    def stop(self) -> None:
        if self._listener.is_alive():
            self._listener.stop()
            self._listener.join(timeout=2)
