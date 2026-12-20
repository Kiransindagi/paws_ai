import json
import logging
import shutil
import threading
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QCloseEvent, QColor, QMouseEvent
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView

from paws_ai.core.paths import renderer_web_dir

logger = logging.getLogger(__name__)

_WEB_ROOT = renderer_web_dir()
_DEFAULT_LOAD_TIMEOUT_MS = 15_000


class _PetWebEnginePage(QWebEnginePage):
    """WebEngine page that forwards JS console diagnostics to Python logging."""

    def javaScriptConsoleMessage(  # noqa: N802
        self,
        level: QWebEnginePage.JavaScriptConsoleMessageLevel,
        message: str,
        lineNumber: int,  # noqa: N803
        sourceID: str,  # noqa: N803
    ) -> None:
        if level == QWebEnginePage.JavaScriptConsoleMessageLevel.ErrorMessageLevel:
            logger.error("Pet renderer JS error (%s:%d): %s", sourceID, lineNumber, message)
        elif level == QWebEnginePage.JavaScriptConsoleMessageLevel.WarningMessageLevel:
            logger.warning("Pet renderer JS warning (%s:%d): %s", sourceID, lineNumber, message)
        else:
            logger.debug("Pet renderer JS (%s:%d): %s", sourceID, lineNumber, message)


class _RendererAssetHandler(BaseHTTPRequestHandler):
    def __init__(
        self,
        *args: object,
        assets: dict[str, tuple[Path, str]],
        **kwargs: object,
    ) -> None:
        self._assets = assets
        super().__init__(*args, **kwargs)

    def do_GET(self) -> None:
        self._serve_file(send_body=True)

    def do_HEAD(self) -> None:
        self._serve_file(send_body=False)

    def _serve_file(self, send_body: bool) -> None:
        route = urlsplit(self.path).path
        asset = self._assets.get(route)
        if asset is None:
            self.send_error(404)
            return

        path, content_type = asset
        try:
            size = path.stat().st_size
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(size))
            self.send_header("Cache-Control", "no-store")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self'; "
                "style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data: blob:; connect-src 'self' blob:; "
                "worker-src 'self' blob:",
            )
            self.end_headers()
            if send_body:
                with path.open("rb") as asset_file:
                    shutil.copyfileobj(asset_file, self.wfile, length=1024 * 1024)
        except (BrokenPipeError, ConnectionResetError):
            logger.debug("Renderer client disconnected while reading %s", path)
        except OSError:
            logger.exception("Could not serve renderer asset: %s", path)

    def log_message(self, format_string: str, *args: object) -> None:
        logger.debug("Renderer HTTP: %s", format_string % args)


class PetModelView(QWebEngineView):
    """Transparent local WebEngine view that loads the pet's GLB with Three.js."""

    model_loaded = Signal()
    model_failed = Signal(str)

    def __init__(
        self,
        model_path: Path,
        parent=None,
        *,
        load_timeout_ms: int = _DEFAULT_LOAD_TIMEOUT_MS,
    ) -> None:
        super().__init__(parent)
        self.model_path = model_path.resolve()
        if not self.model_path.is_file():
            raise FileNotFoundError(f"3D pet model not found: {self.model_path}")

        html_path = _WEB_ROOT / "index.html"
        script_path = _WEB_ROOT / "scene.bundle.js"
        if not html_path.is_file():
            raise FileNotFoundError(f"Renderer page not found: {html_path}")
        if not script_path.is_file():
            raise FileNotFoundError(
                f"Renderer bundle not found: {script_path}. "
                "Build it with npm run build --prefix paws_ai/rendering."
            )

        assets = {
            "/": (html_path, "text/html; charset=utf-8"),
            "/index.html": (html_path, "text/html; charset=utf-8"),
            "/scene.bundle.js": (script_path, "text/javascript; charset=utf-8"),
            "/pet.glb": (self.model_path, "model/gltf-binary"),
        }
        handler = partial(_RendererAssetHandler, assets=assets)
        self._asset_server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self._asset_server.daemon_threads = True
        self._asset_thread = threading.Thread(
            target=lambda: self._asset_server.serve_forever(poll_interval=0.05),
            name="Paws3DAssetServer",
            daemon=True,
        )
        self._asset_thread.start()
        self._server_stopped = False
        self._page_loaded = False
        self._model_loaded = False
        self._failure_reported = False
        self._last_error = ""
        self._animation_enabled = False
        self._latest_pose = (0.0, 0.0, 0.0)
        self._latest_behavior = "idle"
        self._latest_look_x = 0.0
        self._last_sent_pose_key: tuple[float, float, float, str, float] | None = None

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet("background: transparent; border: 0;")
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        page = _PetWebEnginePage(self)
        self.setPage(page)
        self.settings().setAttribute(
            QWebEngineSettings.WebAttribute.WebGLEnabled,
            True,
        )
        page.setBackgroundColor(QColor(0, 0, 0, 0))
        page.renderProcessTerminated.connect(self._on_render_process_terminated)

        self._status_timer = QTimer(self)
        self._status_timer.setInterval(250)
        self._status_timer.timeout.connect(self._check_model_status)
        self._load_timeout_timer = QTimer(self)
        self._load_timeout_timer.setSingleShot(True)
        self._load_timeout_timer.setInterval(max(1, int(load_timeout_ms)))
        self._load_timeout_timer.timeout.connect(self._on_load_timeout)
        self.loadFinished.connect(self._on_page_loaded)

        port = self._asset_server.server_address[1]
        self._load_timeout_timer.start()
        self.setUrl(QUrl(f"http://127.0.0.1:{port}/index.html"))

    @property
    def is_model_loaded(self) -> bool:
        return self._model_loaded

    @property
    def is_failed(self) -> bool:
        return self._failure_reported

    @property
    def last_error(self) -> str:
        return self._last_error

    @property
    def is_shutdown(self) -> bool:
        return self._server_stopped

    def set_pose(
        self,
        offset_x: float,
        offset_y: float,
        rotation_degrees: float,
        behavior: str = "idle",
        look_x: float = 0.0,
    ) -> None:
        self._latest_pose = (offset_x, offset_y, rotation_degrees)
        self._latest_behavior = behavior
        self._latest_look_x = max(-1.0, min(1.0, look_x))
        pose_key = (
            round(offset_x, 2),
            round(offset_y, 2),
            round(rotation_degrees, 1),
            behavior,
            round(self._latest_look_x, 2),
        )
        if self._page_loaded and getattr(self, "_last_sent_pose_key", None) != pose_key:
            self._send_pose()

    def _send_pose(self) -> None:
        self._last_sent_pose_key = (
            round(self._latest_pose[0], 2),
            round(self._latest_pose[1], 2),
            round(self._latest_pose[2], 1),
            self._latest_behavior,
            round(self._latest_look_x, 2),
        )
        pose = json.dumps((*self._latest_pose, self._latest_behavior, self._latest_look_x))
        self.page().runJavaScript(
            f"if (typeof window.setPetPose === 'function') window.setPetPose({pose});"
        )

    def set_animation_enabled(self, enabled: bool) -> None:
        if self._animation_enabled == enabled:
            return
        self._animation_enabled = enabled
        if self._page_loaded and not self._server_stopped:
            self._send_animation_enabled()

    def _send_animation_enabled(self) -> None:
        enabled = json.dumps(self._animation_enabled)
        self.page().runJavaScript(
            "if (typeof window.setPetAnimationEnabled === 'function') "
            f"window.setPetAnimationEnabled({enabled});"
        )

    def _on_page_loaded(self, succeeded: bool) -> None:
        if self._page_loaded or self._failure_reported or self._server_stopped:
            return
        if not succeeded:
            self._fail("The local Three.js page failed to load.")
            return
        self._page_loaded = True
        self._last_sent_pose_key = None
        self._send_pose()
        self._send_animation_enabled()
        self._status_timer.start()

    def _check_model_status(self) -> None:
        self.page().runJavaScript(
            "window.pawsModelStatus || 'loading'",
            self._on_model_status,
        )

    def _on_model_status(self, status: object) -> None:
        if not isinstance(status, str):
            return
        if status == "loaded":
            if self._model_loaded:
                return
            self._status_timer.stop()
            timeout_timer = getattr(self, "_load_timeout_timer", None)
            if timeout_timer is not None:
                timeout_timer.stop()
            self._model_loaded = True
            logger.info("Three.js loaded the GLB model: %s", self.model_path)
            self.model_loaded.emit()
        elif status.startswith("error:"):
            self._fail(status.removeprefix("error:"))

    def _on_load_timeout(self) -> None:
        if self._model_loaded or self._server_stopped or self._failure_reported:
            return
        self._fail("3D model renderer timed out while initializing.")

    def _on_render_process_terminated(
        self,
        _status: object,
        exit_code: int,
    ) -> None:
        if self._server_stopped:
            return
        self._fail(f"3D renderer process terminated (code={exit_code}).")

    def _fail(self, message: str) -> None:
        if self._failure_reported:
            return
        self._failure_reported = True
        self._last_error = message
        self._status_timer.stop()
        timeout_timer = getattr(self, "_load_timeout_timer", None)
        if timeout_timer is not None:
            timeout_timer.stop()
        logger.error("3D renderer error: %s", message)
        self.model_failed.emit(message)

    def shutdown(self) -> None:
        if self._server_stopped:
            return
        self.set_animation_enabled(False)
        if self._page_loaded:
            self.page().runJavaScript(
                "if (typeof window.pawsShutdown === 'function') window.pawsShutdown();"
            )
        self._server_stopped = True
        self._status_timer.stop()
        timeout_timer = getattr(self, "_load_timeout_timer", None)
        if timeout_timer is not None:
            timeout_timer.stop()
        set_url = getattr(self, "setUrl", None)
        if callable(set_url):
            set_url(QUrl("about:blank"))
        self._asset_server.shutdown()
        self._asset_server.server_close()
        self._asset_thread.join(timeout=2)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.parentWidget() is not None:
            self.parentWidget().mousePressEvent(event)
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton and self.parentWidget() is not None:
            self.parentWidget().mouseMoveEvent(event)
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.parentWidget() is not None:
            self.parentWidget().mouseReleaseEvent(event)
            return
        super().mouseReleaseEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:
        self.shutdown()
        super().closeEvent(event)
