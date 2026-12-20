import unittest
from collections.abc import Callable
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from paws_ai.app.hotkeys import GlobalHotkeys
from paws_ai.core.config import Settings


class _FakeListener:
    def __init__(self, hotkeys: dict[str, Callable[[], None]]) -> None:
        self.hotkeys = hotkeys
        self.started = False
        self.stopped = False
        self.join_timeout: float | None = None

    def start(self) -> None:
        self.started = True

    def is_alive(self) -> bool:
        return self.started and not self.stopped

    def stop(self) -> None:
        self.stopped = True

    def join(self, timeout: float | None = None) -> None:
        self.join_timeout = timeout


class GlobalHotkeysTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.application = QApplication.instance() or QApplication([])

    def test_shortcuts_forward_to_callbacks_without_os_input(self) -> None:
        listener: _FakeListener | None = None

        def create_listener(
            hotkeys: dict[str, Callable[[], None]],
        ) -> _FakeListener:
            nonlocal listener
            listener = _FakeListener(hotkeys)
            return listener

        settings = Settings(
            toggle_hotkey="<ctrl>+<alt>+p",
            quit_hotkey="<ctrl>+<alt>+q",
        )
        with patch(
            "paws_ai.app.hotkeys.keyboard.GlobalHotKeys",
            side_effect=create_listener,
        ):
            hotkeys = GlobalHotkeys(settings)

        self.assertIsNotNone(listener)
        assert listener is not None
        toggle_calls: list[bool] = []
        quit_calls: list[bool] = []
        hotkeys.connect(
            lambda: toggle_calls.append(True),
            lambda: quit_calls.append(True),
        )
        listener.hotkeys["<ctrl>+<alt>+p"]()
        listener.hotkeys["<ctrl>+<alt>+q"]()
        hotkeys.start()
        hotkeys.stop()

        self.assertEqual(toggle_calls, [True])
        self.assertEqual(quit_calls, [True])
        self.assertTrue(listener.started)
        self.assertTrue(listener.stopped)
        self.assertEqual(listener.join_timeout, 2)


if __name__ == "__main__":
    unittest.main()
