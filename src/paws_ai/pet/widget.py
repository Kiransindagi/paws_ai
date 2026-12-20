import ctypes
import logging
import math
import os
import random
import sys
import time

from PySide6.QtCore import QPoint, QRect, Qt, QTimer, Signal, Slot
from PySide6.QtGui import (
    QCloseEvent,
    QCursor,
    QGuiApplication,
    QHideEvent,
    QMouseEvent,
    QResizeEvent,
    QScreen,
    QShowEvent,
)
from PySide6.QtWidgets import QApplication, QWidget

from paws_ai.core.paths import pet_model_path
from paws_ai.pet.behavior import BehaviorController, PetBehavior
from paws_ai.pet.events import PetEvent
from paws_ai.pet.preferences import PetPreferences
from paws_ai.pet.rendering.renderer import PetModelView

logger = logging.getLogger(__name__)


def _disable_dwm_frame_effects(hwnd: int) -> None:
    """Disable Windows 11 DWM border/corner/shadow decorations on the transparent pet."""
    if sys.platform != "win32" or not hwnd:
        return
    try:
        dwmapi = ctypes.windll.dwmapi
        nc_disabled = ctypes.c_int(1)  # DWMNCRP_DISABLED
        dwmapi.DwmSetWindowAttribute(
            hwnd,
            2,  # DWMWA_NCRENDERING_POLICY
            ctypes.byref(nc_disabled),
            ctypes.sizeof(nc_disabled),
        )
        no_round = ctypes.c_int(1)  # DWMWCP_DONOTROUND
        dwmapi.DwmSetWindowAttribute(
            hwnd,
            33,  # DWMWA_WINDOW_CORNER_PREFERENCE
            ctypes.byref(no_round),
            ctypes.sizeof(no_round),
        )
        no_border = ctypes.c_uint(0xFFFFFFFE)  # DWMWA_COLOR_NONE
        dwmapi.DwmSetWindowAttribute(
            hwnd,
            34,  # DWMWA_BORDER_COLOR
            ctypes.byref(no_border),
            ctypes.sizeof(no_border),
        )
    except Exception:
        logger.debug("Could not disable DWM frame effects on pet window.", exc_info=True)


class PetWidget(QWidget):
    """A transparent, draggable desktop pet that wanders around its screen."""

    renderer_failed = Signal(str)

    def __init__(
        self,
        movement_speed: float,
        movement_interval_ms: int,
        preferences: PetPreferences | None = None,
    ) -> None:
        super().__init__()
        self._movement_speed = movement_speed
        self._walk_speed = movement_speed
        self._drag_offset: QPoint | None = None
        self._drag_start_global: QPoint | None = None
        self._drag_moved = False
        self._movement_paused = False
        self._preferences = preferences or PetPreferences()
        self._target = QPoint()
        self._last_motion_at = time.monotonic()
        self._behavior_controller = BehaviorController(
            preferences=self._preferences,
        )
        self._renderer_failed = False
        self._renderer_error = ""
        self._renderer_shutdown = False
        self._desired_visible = False

        self._model_path = pet_model_path()
        self.setWindowTitle("PAWS AI 3D Pet")
        self.setFixedSize(190, 190)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMouseTracking(True)

        self._renderer = self._create_renderer()

        self._movement_timer = QTimer(self)
        self._movement_timer.setInterval(movement_interval_ms)
        self._movement_timer.timeout.connect(self._step)

        self._animation_timer = QTimer(self)
        self._animation_timer.setInterval(80)
        self._animation_timer.timeout.connect(self._on_animation_tick)

        self._place_initially()
        self._render_pose()

    def _create_renderer(self) -> PetModelView:
        renderer = PetModelView(self._model_path, self)
        renderer.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        renderer.setGeometry(self.rect())
        loaded_sig = getattr(renderer, "model_loaded", None)
        if loaded_sig is not None and hasattr(loaded_sig, "connect"):
            loaded_sig.connect(self._on_renderer_loaded)
        failed_sig = getattr(renderer, "model_failed", None)
        if failed_sig is not None and hasattr(failed_sig, "connect"):
            failed_sig.connect(self._on_renderer_failed)
        return renderer

    def _recreate_renderer(self) -> None:
        old_renderer = self._renderer
        old_renderer.hide()
        old_renderer.setParent(None)
        old_renderer.deleteLater()
        self._renderer_shutdown = False
        self._renderer_failed = False
        self._renderer_error = ""
        self._renderer = self._create_renderer()
        self._renderer.show()
        self._render_pose()

    @property
    def is_renderer_healthy(self) -> bool:
        return not self._renderer_failed and not self._renderer_shutdown

    @property
    def last_renderer_error(self) -> str:
        return self._renderer_error

    @property
    def desired_visible(self) -> bool:
        return self._desired_visible

    def _on_renderer_loaded(self) -> None:
        if self._renderer_failed or self._renderer_shutdown:
            return
        if self._desired_visible:
            super().setVisible(True)
            self._render_pose()

    def _on_renderer_failed(self, message: str) -> None:
        self._renderer_failed = True
        self._renderer_error = message
        self._desired_visible = False
        self._movement_timer.stop()
        self._animation_timer.stop()
        if self.isVisible():
            super().setVisible(False)
        logger.error("PetWidget hiding due to renderer failure: %s", message)
        self.renderer_failed.emit(message)

    def request_show_when_ready(self) -> bool:
        """Show the pet once the 3D renderer is loaded; never display an empty popup."""
        if self._renderer_failed:
            logger.warning("Cannot show pet because renderer failed: %s", self._renderer_error)
            self.renderer_failed.emit(self._renderer_error)
            return False
        if self._renderer_shutdown:
            self._recreate_renderer()
        self._desired_visible = True
        if getattr(self._renderer, "is_model_loaded", True):
            super().setVisible(True)
            self._render_pose()
        return True

    def setVisible(self, visible: bool) -> None:  # noqa: N802
        if not visible:
            self._desired_visible = False
            super().setVisible(False)
            return
        if self._renderer_failed:
            logger.warning(
                "Refusing to show pet because renderer failed: %s",
                self._renderer_error,
            )
            return
        if self._renderer_shutdown:
            self._recreate_renderer()
            self._desired_visible = True
            if getattr(self._renderer, "is_model_loaded", True):
                super().setVisible(True)
            return
        self._desired_visible = True
        if getattr(self._renderer, "is_model_loaded", True):
            super().setVisible(True)
            self._render_pose()

    def toggle_visibility(self) -> bool:
        """Toggle pet visibility safely without leaving an empty popup visible."""
        if self.isVisible() or self._desired_visible:
            self.setVisible(False)
            return False
        return self.request_show_when_ready()

    @property
    def movement_enabled(self) -> bool:
        return self._preferences.autonomous_behavior_enabled and not self._movement_paused

    def set_movement_enabled(self, enabled: bool) -> None:
        was_enabled = self.movement_enabled
        self._movement_paused = not enabled
        is_enabled = self.movement_enabled
        if was_enabled == is_enabled:
            return
        now = time.monotonic()
        self._last_motion_at = now
        if is_enabled:
            self._behavior_controller.resume(now)
            if self._preferences.movement_frequency > 0:
                self._start_wandering(now)
        elif not self._preferences.autonomous_behavior_enabled:
            self._target = self.pos()
        else:
            self._target = self.pos()
            self._behavior_controller.pause(now)

    def apply_preferences(self, preferences: PetPreferences) -> None:
        was_enabled = self.movement_enabled
        self._preferences = preferences
        now = time.monotonic()
        self._behavior_controller.configure(preferences, now)
        if not self.movement_enabled:
            self._target = self.pos()
        elif not was_enabled and not self._movement_paused:
            self._behavior_controller.resume(now)
        self._render_pose()

    @Slot(object)
    def dispatch_pet_event(self, event: PetEvent) -> bool:
        """Accept future productivity events without coupling to monitoring."""
        handled = self._behavior_controller.handle_event(event, time.monotonic())
        if handled:
            self._render_pose()
        return handled

    def _place_initially(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            logger.warning("No primary screen is available for initial pet placement.")
            return
        bounds = screen.availableGeometry()
        self.move(
            self._clamp_position(
                QPoint(
                    bounds.right() - self.width() - 24,
                    bounds.bottom() - self.height() - 48,
                )
            )
        )
        self._target = self.pos()

    def _screen_for_center(self, center: QPoint) -> QScreen | None:
        screen = QGuiApplication.screenAt(center)
        if screen is not None:
            return screen

        screens = QGuiApplication.screens()
        if screens:

            def distance_to_screen(candidate: QScreen) -> int:
                geometry = candidate.geometry()
                dx = max(geometry.left() - center.x(), 0, center.x() - geometry.right())
                dy = max(geometry.top() - center.y(), 0, center.y() - geometry.bottom())
                return dx * dx + dy * dy

            return min(screens, key=distance_to_screen)
        return self.screen() or QGuiApplication.primaryScreen()

    def _current_screen_bounds(self) -> QRect:
        screen = self._screen_for_center(self.frameGeometry().center())
        return screen.geometry() if screen is not None else self.geometry()

    def _edge_overhang(self) -> QPoint:
        # Keep the transparent window margin off-screen so the cat can approach edges.
        return QPoint(self.width() * 22 // 100, self.height() * 14 // 100)

    def _clamp_position(self, position: QPoint) -> QPoint:
        center = position + QPoint(self.width() // 2, self.height() // 2)
        screen = self._screen_for_center(center)
        if screen is None:
            return position

        bounds = screen.geometry()
        overhang = self._edge_overhang()
        max_x = max(bounds.left(), bounds.right() - self.width() + 1) + overhang.x()
        max_y = max(bounds.top(), bounds.bottom() - self.height() + 1) + overhang.y()
        return QPoint(
            min(max(position.x(), bounds.left() - overhang.x()), max_x),
            min(max(position.y(), bounds.top() - overhang.y()), max_y),
        )

    def _choose_target(self) -> QPoint:
        bounds = self._current_screen_bounds()
        overhang = self._edge_overhang()
        min_x = bounds.left() - overhang.x()
        min_y = bounds.top() - overhang.y()
        max_x = max(bounds.left(), bounds.right() - self.width() + 1) + overhang.x()
        max_y = max(bounds.top(), bounds.bottom() - self.height() + 1) + overhang.y()
        if random.random() < 0.35:
            edge = random.choice(("left", "right", "top", "bottom"))
            if edge == "left":
                return QPoint(min_x, random.randint(min_y, max_y))
            if edge == "right":
                return QPoint(max_x, random.randint(min_y, max_y))
            if edge == "top":
                return QPoint(random.randint(min_x, max_x), min_y)
            return QPoint(random.randint(min_x, max_x), max_y)
        return QPoint(
            random.randint(min_x, max_x),
            random.randint(min_y, max_y),
        )

    def _start_wandering(
        self,
        now: float,
        target: QPoint | None = None,
    ) -> None:
        self._target = self._clamp_position(self._choose_target() if target is None else target)
        self._walk_speed = (
            self._movement_speed
            * self._behavior_controller.movement_speed_multiplier
            * random.uniform(0.7, 1.3)
        )
        self._behavior_controller.start_walking(now)

    def _step(self) -> None:
        now = time.monotonic()
        if QApplication.activeModalWidget() is not None:
            self._last_motion_at = now
            return
        elapsed = min(now - self._last_motion_at, 0.1)
        self._last_motion_at = now
        behavior = self._behavior_controller.update(now)
        if not self.movement_enabled or self._drag_offset is not None:
            return

        if behavior is not PetBehavior.WALKING:
            if not self._behavior_controller.should_start_walking(now):
                return
            self._start_wandering(now, self._cursor_approach_target(now))

        current = self.pos()
        delta_x = self._target.x() - current.x()
        delta_y = self._target.y() - current.y()
        distance = math.hypot(delta_x, delta_y)
        if distance < 1:
            self._behavior_controller.stop_walking(now)
            return

        step_distance = self._walk_speed * elapsed
        if distance <= step_distance:
            next_pos = self._clamp_position(self._target)
            if next_pos != current:
                self.move(next_pos)
            return
        next_pos = self._clamp_position(
            QPoint(
                current.x() + round(delta_x * step_distance / distance),
                current.y() + round(delta_y * step_distance / distance),
            )
        )
        if next_pos != current:
            self.move(next_pos)

    def _cursor_approach_target(self, now: float) -> QPoint | None:
        if not self._preferences.cursor_interaction_enabled:
            return None
        cursor = QCursor.pos()
        screen = self._screen_for_center(self.frameGeometry().center())
        if screen is None or QGuiApplication.screenAt(cursor) != screen:
            return None
        center = self.frameGeometry().center()
        distance = math.hypot(cursor.x() - center.x(), cursor.y() - center.y())
        radius = 150 + 3 * self._preferences.interaction_sensitivity
        if not self._behavior_controller.should_approach_cursor(
            now,
            distance,
            radius,
        ):
            return None
        return cursor - QPoint(self.width() // 2, self.height() // 2)

    def _on_animation_tick(self) -> None:
        if not self.isVisible() or QApplication.activeModalWidget() is not None:
            return
        self._render_pose()

    def _render_pose(self) -> None:
        direction = 1 if self._target.x() >= self.x() else -1
        pose = self._behavior_controller.pose(time.monotonic(), direction)
        look_x = 0.0
        if self._preferences.cursor_interaction_enabled:
            screen_bounds = self._current_screen_bounds()
            half_width = max(1.0, screen_bounds.width() / 2.0)
            center_x = self.frameGeometry().center().x()
            look_x = max(
                -1.0,
                min(1.0, (QCursor.pos().x() - center_x) / half_width),
            )
        self._renderer.set_pose(
            pose.offset_x,
            pose.offset_y,
            pose.rotation_degrees,
            self._behavior_controller.behavior.value,
            look_x,
        )

    def showEvent(self, event: QShowEvent) -> None:
        if sys.platform == "win32" and os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            _disable_dwm_frame_effects(int(self.winId()))
        self._behavior_controller.set_visible(True, time.monotonic())
        self._renderer.set_animation_enabled(True)
        if not self._movement_timer.isActive():
            self._movement_timer.start()
        if not self._animation_timer.isActive():
            self._animation_timer.start()
        super().showEvent(event)

    def hideEvent(self, event: QHideEvent) -> None:
        now = time.monotonic()
        self._drag_offset = None
        self._drag_start_global = None
        self._drag_moved = False
        self._behavior_controller.set_visible(False, now)
        self._movement_timer.stop()
        self._animation_timer.stop()
        self._renderer.set_animation_enabled(False)
        super().hideEvent(event)

    def resizeEvent(self, event: QResizeEvent) -> None:
        self._renderer.setGeometry(self.rect())
        super().resizeEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.pos()
            self._drag_start_global = event.globalPosition().toPoint()
            self._drag_moved = False
            self._behavior_controller.begin_drag(time.monotonic())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            global_position = event.globalPosition().toPoint()
            if self._drag_start_global is not None:
                delta = global_position - self._drag_start_global
                distance = math.hypot(delta.x(), delta.y())
                if distance >= QGuiApplication.styleHints().startDragDistance():
                    self._drag_moved = True
            if self._drag_moved:
                self.move(self._clamp_position(global_position - self._drag_offset))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._drag_offset is not None:
            was_dragged = self._drag_moved
            self._drag_offset = None
            self._drag_start_global = None
            self._drag_moved = False
            now = time.monotonic()
            self._last_motion_at = now
            self.move(self._clamp_position(self.pos()))
            self._target = self.pos()
            if was_dragged and self._preferences.cursor_interaction_enabled:
                self._behavior_controller.handle_drag_release(now)
            else:
                self._behavior_controller.end_drag(now)
            if not was_dragged and self._preferences.cursor_interaction_enabled:
                self._behavior_controller.handle_click(now)
            event.accept()
            self._render_pose()
            return
        super().mouseReleaseEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:
        self._desired_visible = False
        self._movement_timer.stop()
        self._animation_timer.stop()
        self._renderer.shutdown()
        self._renderer_shutdown = True
        super().closeEvent(event)
