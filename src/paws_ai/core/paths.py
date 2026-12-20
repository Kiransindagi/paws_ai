"""Centralized, wheel-safe resource and data-directory path resolution.

Works consistently in both development checkouts (``src/`` layout) and installed
packages (wheels), while keeping user-writable SQLite data strictly outside the
package directory.
"""

from __future__ import annotations

import os
import sys
from importlib import resources
from pathlib import Path

_APP_DIR_NAME = "PAWS AI"
_PET_MODEL_DEFAULT = "cat.glb"


def data_dir() -> Path:
    """Return the user-writable application data directory."""
    configured = os.getenv("PAWS_DATA_DIR")
    if configured:
        return Path(configured).expanduser()
    local_app_data = os.getenv("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / _APP_DIR_NAME
    return Path.home() / "AppData" / "Local" / _APP_DIR_NAME


def default_activity_database_path() -> Path:
    """Return the default SQLite activity database path (unchanged from Day 1)."""
    return data_dir() / "activity.sqlite3"


def _find_checkout_root() -> Path | None:
    """Locate the repository root in development checkouts without hardcoded depths."""
    here = Path(__file__).resolve()
    for ancestor in here.parents:
        if (ancestor / "assets" / "pet" / _PET_MODEL_DEFAULT).is_file():
            return ancestor
    return None


def assets_dir() -> Path:
    """Resolve the read-only application assets directory."""
    override = os.getenv("PAWS_ASSETS_DIR")
    if override:
        override_path = Path(override).expanduser()
        if override_path.exists():
            return override_path

    # Development checkout (repo_root/assets/pet/cat.glb)
    checkout_root = _find_checkout_root()
    if checkout_root is not None:
        return checkout_root / "assets"

    # Installed wheel data_files location: <prefix>/share/paws_ai/assets
    prefix_assets = Path(sys.prefix) / "share" / "paws_ai" / "assets"
    if prefix_assets.exists():
        return prefix_assets

    # Fallback: site-packages sibling or user-base share directory
    import site

    candidates: list[Path] = []
    for base in (getattr(site, "USER_BASE", None),):
        if base:
            candidates.append(Path(base) / "share" / "paws_ai" / "assets")
    for ancestor in Path(__file__).resolve().parents:
        candidates.append(ancestor / "share" / "paws_ai" / "assets")
    for candidate in candidates:
        if candidate.exists():
            return candidate

    return prefix_assets


def pet_model_path(filename: str = _PET_MODEL_DEFAULT) -> Path:
    """Return the path to a production 3D pet model asset."""
    return assets_dir() / "pet" / filename


def branding_logo_path(filename: str = "paws-ai-logo.png") -> Path:
    """Return the path to the official PAWS AI branding logo asset."""
    return assets_dir() / "branding" / filename


def renderer_web_dir() -> Path:
    """Resolve the packaged Three.js renderer web directory."""
    traversable = resources.files("paws_ai.pet.rendering").joinpath("web")
    return Path(str(traversable))


def renderer_html_path() -> Path:
    """Return the packaged renderer ``index.html`` path."""
    return renderer_web_dir() / "index.html"


def renderer_bundle_path() -> Path:
    """Return the packaged renderer ``scene.bundle.js`` path."""
    return renderer_web_dir() / "scene.bundle.js"


def config_example_path() -> Path | None:
    """Return ``.env.example`` in a development checkout, or ``None`` if installed."""
    checkout_root = _find_checkout_root()
    if checkout_root is None:
        return None
    candidate = checkout_root / ".env.example"
    return candidate if candidate.is_file() else None
