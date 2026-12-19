import json
import struct
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.request import urlopen
from unittest.mock import Mock

from paws_ai.rendering.renderer import (
    PetModelView,
    _RendererAssetHandler,
    _WEB_ROOT,
)


class RendererCallbackTests(unittest.TestCase):
    def test_cat_glb_contains_embedded_textures_rig_and_expected_clips(self) -> None:
        model_path = (
            Path(__file__).resolve().parents[1]
            / "assets"
            / "pet"
            / "cat.glb"
        )
        data = model_path.read_bytes()
        magic, version, total_length = struct.unpack_from("<4sII", data)
        json_length, json_type = struct.unpack_from("<I4s", data, 12)
        document = json.loads(data[20 : 20 + json_length].decode("utf-8"))

        self.assertEqual(magic, b"glTF")
        self.assertEqual(version, 2)
        self.assertEqual(total_length, len(data))
        self.assertEqual(json_type, b"JSON")
        self.assertEqual(
            {mesh["name"] for mesh in document["meshes"]},
            {"cat_LOD0", "cat_LOD1"},
        )
        self.assertEqual(
            document["accessors"][
                document["meshes"][0]["primitives"][0]["indices"]
            ]["count"]
            // 3,
            7_188,
        )
        self.assertEqual(
            document["accessors"][
                document["meshes"][1]["primitives"][0]["indices"]
            ]["count"]
            // 3,
            2_452,
        )
        self.assertEqual(len(document["skins"][0]["joints"]), 19)
        self.assertEqual(
            {clip["name"] for clip in document["animations"]},
            {
                "idle",
                "idle_alt",
                "walk",
                "run",
                "jump",
                "eat",
                "sit",
                "sleep",
                "attack",
                "call",
                "hit",
                "death",
                "assist",
            },
        )
        self.assertTrue(
            all("bufferView" in image for image in document["images"])
        )

    def test_repeated_loaded_status_emits_once(self) -> None:
        model_loaded = Mock()
        view = SimpleNamespace(
            _model_loaded=False,
            _status_timer=SimpleNamespace(stop=Mock()),
            model_path=Path("cat.glb"),
            model_loaded=SimpleNamespace(emit=model_loaded),
        )

        PetModelView._on_model_status(view, "loaded")
        PetModelView._on_model_status(view, "loaded")

        self.assertTrue(view._model_loaded)
        model_loaded.assert_called_once_with()
        view._status_timer.stop.assert_called_once_with()

    def test_pose_and_animation_state_are_sent_to_the_page(self) -> None:
        page = SimpleNamespace(runJavaScript=Mock())
        view = SimpleNamespace(
            _page_loaded=True,
            _latest_pose=(1.0, 2.0, 3.0),
            _latest_behavior="walking",
            _latest_look_x=0.4,
            _animation_enabled=False,
            _server_stopped=False,
            page=lambda: page,
        )
        view._send_animation_enabled = (
            lambda: PetModelView._send_animation_enabled(view)
        )

        PetModelView._send_pose(view)
        PetModelView.set_animation_enabled(view, True)

        self.assertIn(
            "window.setPetPose([1.0, 2.0, 3.0, \"walking\", 0.4])",
            page.runJavaScript.call_args_list[0].args[0],
        )
        self.assertIn(
            "window.setPetAnimationEnabled(true)",
            page.runJavaScript.call_args_list[1].args[0],
        )
        self.assertTrue(view._animation_enabled)

    def test_asset_server_allows_blob_fetches_required_by_gltf_loader(self) -> None:
        assets = {"/": (_WEB_ROOT / "index.html", "text/html; charset=utf-8")}
        handler = partial(_RendererAssetHandler, assets=assets)
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urlopen(f"http://127.0.0.1:{server.server_port}/") as response:
                policy = response.headers["Content-Security-Policy"]
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

        self.assertIn("connect-src 'self' blob:", policy)

    def test_shutdown_disposes_page_renderer_and_is_idempotent(self) -> None:
        page = SimpleNamespace(runJavaScript=Mock())
        asset_server = SimpleNamespace(
            shutdown=Mock(),
            server_close=Mock(),
        )
        asset_thread = SimpleNamespace(join=Mock())
        view = SimpleNamespace(
            _server_stopped=False,
            _animation_enabled=True,
            _page_loaded=True,
            _status_timer=SimpleNamespace(stop=Mock()),
            _asset_server=asset_server,
            _asset_thread=asset_thread,
            page=lambda: page,
        )
        view.set_animation_enabled = (
            lambda enabled: PetModelView.set_animation_enabled(view, enabled)
        )
        view._send_animation_enabled = (
            lambda: PetModelView._send_animation_enabled(view)
        )

        PetModelView.shutdown(view)
        PetModelView.shutdown(view)

        calls = [call.args[0] for call in page.runJavaScript.call_args_list]
        self.assertTrue(
            any("setPetAnimationEnabled(false)" in call for call in calls)
        )
        self.assertTrue(any("window.pawsShutdown()" in call for call in calls))
        asset_server.shutdown.assert_called_once_with()
        asset_server.server_close.assert_called_once_with()
        asset_thread.join.assert_called_once_with(timeout=2)


if __name__ == "__main__":
    unittest.main()
