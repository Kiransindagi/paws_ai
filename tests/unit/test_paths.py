"""Unit tests for centralized, wheel-safe resource and data path resolution."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from paws_ai.core import paths


class CorePathsTests(unittest.TestCase):
    def test_data_dir_and_db_path_preserve_default_and_env_override(self) -> None:
        with patch.dict(os.environ, {"LOCALAPPDATA": r"C:\FakeLocal"}, clear=False):
            env = {k: v for k, v in os.environ.items() if k != "PAWS_DATA_DIR"}
            with patch.dict(os.environ, env, clear=True):
                self.assertEqual(paths.data_dir(), Path(r"C:\FakeLocal\PAWS AI"))
                self.assertEqual(
                    paths.default_activity_database_path(),
                    Path(r"C:\FakeLocal\PAWS AI\activity.sqlite3"),
                )

        with patch.dict(os.environ, {"PAWS_DATA_DIR": r"C:\CustomData"}, clear=False):
            self.assertEqual(paths.data_dir(), Path(r"C:\CustomData"))
            self.assertEqual(
                paths.default_activity_database_path(),
                Path(r"C:\CustomData\activity.sqlite3"),
            )

    def test_dev_checkout_resolves_production_pet_and_renderer_assets(self) -> None:
        self.assertTrue(paths.pet_model_path().is_file())
        self.assertEqual(paths.pet_model_path().name, "cat.glb")
        self.assertTrue(paths.branding_logo_path().is_file())
        self.assertEqual(paths.branding_logo_path().name, "paws-ai-logo.png")
        self.assertTrue(paths.renderer_html_path().is_file())
        self.assertTrue(paths.renderer_bundle_path().is_file())
        example = paths.config_example_path()
        self.assertIsNotNone(example)
        assert example is not None
        self.assertTrue(example.is_file())

    def test_assets_dir_honors_env_override(self) -> None:
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.dict(os.environ, {"PAWS_ASSETS_DIR": directory}, clear=False),
        ):
            self.assertEqual(paths.assets_dir(), Path(directory))

    def test_assets_dir_falls_back_to_installed_prefix_share(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            share_assets = Path(directory) / "share" / "paws_ai" / "assets"
            (share_assets / "pet").mkdir(parents=True)
            with (
                patch.object(paths, "_find_checkout_root", return_value=None),
                patch.object(paths.sys, "prefix", directory),
                patch.dict(
                    os.environ,
                    {k: v for k, v in os.environ.items() if k != "PAWS_ASSETS_DIR"},
                    clear=True,
                ),
            ):
                self.assertEqual(paths.assets_dir(), share_assets)


if __name__ == "__main__":
    unittest.main()
